package com.safesiren.backend.global.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.user.entity.UserRole;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.FilterChain;
import java.util.Optional;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.CannotCreateTransactionException;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

@ExtendWith(MockitoExtension.class)
class JwtAuthenticationFilterTest {

    @Mock
    private JwtProvider jwtProvider;

    @Mock
    private AccessTokenChecker accessTokenChecker;

    @Spy
    private ObjectMapper objectMapper = new ObjectMapper(); // 장애 시 JSON 응답용 (진짜 객체)

    @InjectMocks
    private JwtAuthenticationFilter filter;

    private final FilterChain chain = mock(FilterChain.class);

    @AfterEach
    void clear() {
        SecurityContextHolder.clearContext(); // 다른 테스트에 로그인 상태가 새지 않게
    }

    @Test
    void 권한은_토큰의_role_이_아니라_DB_의_지금_값() throws Exception {
        givenAccessToken("token", "7", "ADMIN"); // 토큰에는 ADMIN
        given(accessTokenChecker.currentRole(7L, "sid-a")).willReturn(Optional.of(UserRole.USER)); // DB 는 USER

        MockHttpServletRequest request = bearer("token");
        filter.doFilter(request, new MockHttpServletResponse(), chain);

        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        assertThat(auth.getPrincipal()).isEqualTo(7L);
        assertThat(auth.getAuthorities()).extracting("authority").containsExactly("ROLE_USER");
        verify(chain).doFilter(eq(request), any()); // 다음 필터로 넘김
    }

    @Test
    void 다른_기기_로그인_로그아웃_탈퇴_정지면_인증하지_않음() throws Exception {
        givenAccessToken("token", "7", "ADMIN");
        given(accessTokenChecker.currentRole(7L, "sid-a")).willReturn(Optional.empty());

        filter.doFilter(bearer("token"), new MockHttpServletResponse(), chain);

        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull(); // → 보호된 API 는 401
    }

    @Test
    void 만료_위조_토큰이면_계정_확인도_하지_않음() throws Exception {
        given(jwtProvider.parse("bad")).willThrow(new JwtException("expired"));

        filter.doFilter(bearer("bad"), new MockHttpServletResponse(), chain);

        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull();
        verifyNoInteractions(accessTokenChecker);
    }

    @Test
    void Refresh_토큰으로는_인증하지_않음() throws Exception {
        Claims claims = mock(Claims.class);
        given(claims.get("type", String.class)).willReturn(JwtProvider.TYPE_REFRESH);
        given(jwtProvider.parse("refresh")).willReturn(claims);

        filter.doFilter(bearer("refresh"), new MockHttpServletResponse(), chain);

        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull();
        verifyNoInteractions(accessTokenChecker);
    }

    @Test
    void 로그인_재발급_로그아웃_주소는_토큰을_확인하지_않음() throws Exception {
        MockHttpServletRequest request = bearer("token");
        request.setRequestURI("/api/auth/refresh");

        filter.doFilter(request, new MockHttpServletResponse(), chain);

        verifyNoInteractions(jwtProvider, accessTokenChecker); // Redis·DB 조회 없음
        verify(chain).doFilter(eq(request), any());
    }

    @Test
    void Redis_DB_장애면_401_이_아니라_공통_형식의_500() throws Exception {
        givenAccessToken("token", "7", "USER");
        given(accessTokenChecker.currentRole(7L, "sid-a")).willThrow(new QueryTimeoutException("redis down"));
        MockHttpServletResponse response = new MockHttpServletResponse();

        filter.doFilter(bearer("token"), response, chain);

        assertThat(response.getStatus()).isEqualTo(500);
        assertThat(response.getContentAsString()).contains("INTERNAL_SERVER_ERROR");
        verifyNoInteractions(chain); // 다음 단계로 넘기지 않음
    }

    @Test
    void DB_연결_실패_트랜잭션_예외도_401_이_아니라_공통_형식의_500() throws Exception {
        givenAccessToken("token", "7", "USER");
        given(accessTokenChecker.currentRole(7L, "sid-a"))
                .willThrow(new CannotCreateTransactionException("db down")); // DataAccessException 계열이 아님
        MockHttpServletResponse response = new MockHttpServletResponse();

        filter.doFilter(bearer("token"), response, chain);

        assertThat(response.getStatus()).isEqualTo(500);
        assertThat(response.getContentAsString()).contains("INTERNAL_SERVER_ERROR");
        verifyNoInteractions(chain);
    }

    private MockHttpServletRequest bearer(String token) {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader("Authorization", "Bearer " + token);
        return request;
    }

    private void givenAccessToken(String token, String subject, String role) {
        Claims claims = mock(Claims.class);
        given(claims.get("type", String.class)).willReturn(JwtProvider.TYPE_ACCESS);
        given(claims.getSubject()).willReturn(subject);
        given(claims.get(JwtProvider.CLAIM_SESSION_ID, String.class)).willReturn("sid-a");
        given(jwtProvider.parse(token)).willReturn(claims);
    }
}
