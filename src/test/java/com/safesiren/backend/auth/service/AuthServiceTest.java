package com.safesiren.backend.auth.service;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.user.repository.UserRepository;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.crypto.password.PasswordEncoder;

/** AUTH-03 로그아웃 서비스 테스트 (Redis·DB 없이 가짜 객체로) */
@ExtendWith(MockitoExtension.class)
class AuthServiceTest {

    @Mock
    private UserRepository userRepository;

    @Mock
    private PasswordEncoder passwordEncoder;

    @Mock
    private JwtProvider jwtProvider;

    @Mock
    private RefreshTokenStore refreshTokenStore;

    @InjectMocks
    private AuthService authService;

    @ParameterizedTest
    @NullAndEmptySource
    void 쿠키가_없으면_아무것도_안_함(String noCookie) {
        authService.logout(noCookie);

        verifyNoInteractions(jwtProvider, refreshTokenStore);
    }

    @Test
    void 만료되거나_위조된_토큰이면_Redis_를_건드리지_않음() {
        given(jwtProvider.parse("bad")).willThrow(new JwtException("expired"));

        authService.logout("bad"); // 예외 없이 끝나야 함 (→ 204)

        verifyNoInteractions(refreshTokenStore);
    }

    @Test
    void Access_토큰이면_Redis_를_건드리지_않음() {
        givenClaims("access", JwtProvider.TYPE_ACCESS, null);

        authService.logout("access");

        verifyNoInteractions(refreshTokenStore);
    }

    @Test
    void 저장된_최신_Refresh_토큰이면_삭제() {
        givenClaims("latest", JwtProvider.TYPE_REFRESH, "7");
        given(refreshTokenStore.matches(7L, "latest")).willReturn(true);
        given(jwtProvider.getAccessExpirationMs()).willReturn(1_800_000L);

        authService.logout("latest");

        verify(refreshTokenStore).delete(7L);
        verify(refreshTokenStore).markLoggedOut(7L, 1_800_000L); // 남은 Access 토큰도 막음
    }

    @Test
    void 이미_교체된_옛_토큰이면_지금_세션을_지우지_않음() {
        givenClaims("old", JwtProvider.TYPE_REFRESH, "7");
        given(refreshTokenStore.matches(7L, "old")).willReturn(false);

        authService.logout("old");

        verify(refreshTokenStore, never()).delete(any());
        verify(refreshTokenStore, never()).markLoggedOut(any(), anyLong());
    }

    /** 토큰을 해석하면 이 type·subject 가 나오도록 설정 */
    private void givenClaims(String token, String type, String subject) {
        Claims claims = mock(Claims.class);
        given(claims.get("type", String.class)).willReturn(type);
        if (subject != null) {
            given(claims.getSubject()).willReturn(subject);
        }
        given(jwtProvider.parse(token)).willReturn(claims);
    }
}