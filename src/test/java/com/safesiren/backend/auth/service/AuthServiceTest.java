package com.safesiren.backend.auth.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.auth.dto.LoginRequest;
import com.safesiren.backend.auth.service.RefreshTokenStore.RotateResult;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserStatus;
import com.safesiren.backend.user.repository.UserRepository;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

/** AUTH-01 로그인·AUTH-02 재발급·AUTH-03 로그아웃 서비스 테스트 (Redis·DB 없이 가짜 객체로) */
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
    
    @Mock
    private S3UrlService s3UrlService;

    @InjectMocks
    private AuthService authService;

    // ===== 로그인 (AUTH-01) =====

    @Test
    void 로그인하면_새_세션_번호로_Refresh_를_저장() {
        User user = activeUser();
        ReflectionTestUtils.setField(user, "id", 7L);
        given(userRepository.findByEmailAndDeletedAtIsNull("a@test.com")).willReturn(Optional.of(user));
        given(passwordEncoder.matches("pw", "hash")).willReturn(true);
        given(jwtProvider.createRefreshToken(eq(7L), eq("USER"), anyString())).willReturn("refresh");

        var result = authService.login(new LoginRequest("a@test.com", "pw"));

        ArgumentCaptor<String> sid = ArgumentCaptor.forClass(String.class);
        verify(jwtProvider).createRefreshToken(eq(7L), eq("USER"), sid.capture());
        verify(refreshTokenStore).save(eq(7L), eq(sid.getValue()), eq("refresh"), anyLong()); // 이 기기를 지금 기기로 저장
        verify(jwtProvider).createAccessToken(7L, "USER", sid.getValue()); // Access 에도 같은 세션 번호
        assertThat(sid.getValue()).isNotBlank();
        assertThat(result.refreshToken()).isEqualTo("refresh");
    }

    @Test
    void 이메일_앞뒤_공백과_대문자는_소문자로_맞춰서_찾음() {
        User user = activeUser();
        ReflectionTestUtils.setField(user, "id", 7L);
        given(userRepository.findByEmailAndDeletedAtIsNull("a@test.com")).willReturn(Optional.of(user));
        given(passwordEncoder.matches("pw", "hash")).willReturn(true);

        authService.login(new LoginRequest(" A@Test.COM ", "pw"));

        verify(userRepository).findByEmailAndDeletedAtIsNull("a@test.com");
    }

    @Test
    void 비밀번호는_대소문자를_그대로_비교함() {
        given(userRepository.findByEmailAndDeletedAtIsNull("a@test.com")).willReturn(Optional.of(activeUser()));
        given(passwordEncoder.matches("PW", "hash")).willReturn(false); // 저장된 건 "pw"

        assertThatThrownBy(() -> authService.login(new LoginRequest("a@test.com", "PW")))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.AUTH_LOGIN_FAILED);
    }

    @Test
    void 로그인_응답에_프로필_사진_주소가_들어감() {
        User user = activeUser();
        ReflectionTestUtils.setField(user, "id", 7L);
        ReflectionTestUtils.setField(user, "imageKey", "profile/7.png");
        given(userRepository.findByEmailAndDeletedAtIsNull("a@test.com")).willReturn(Optional.of(user));
        given(passwordEncoder.matches("pw", "hash")).willReturn(true);
        given(s3UrlService.presignGet("profile/7.png")).willReturn("https://s3/profile/7.png?sig");

        var result = authService.login(new LoginRequest("a@test.com", "pw"));

        assertThat(result.body().user().profileImageUrl()).isEqualTo("https://s3/profile/7.png?sig");
    }

    @Test
    void 사진이_없으면_프로필_사진_주소는_null() {
        User user = activeUser();
        ReflectionTestUtils.setField(user, "id", 7L);
        given(userRepository.findByEmailAndDeletedAtIsNull("a@test.com")).willReturn(Optional.of(user));
        given(passwordEncoder.matches("pw", "hash")).willReturn(true);

        var result = authService.login(new LoginRequest("a@test.com", "pw"));

        assertThat(result.body().user().profileImageUrl()).isNull(); // presignGet(null) → null
    }

    // ===== 재발급 (AUTH-02) =====

    @Test
    void 쿠키가_없으면_재발급_거부() {
        assertRefreshExpired(null);
        verifyNoInteractions(refreshTokenStore);
    }

    @Test
    void 세션_번호가_없는_옛_토큰이면_다시_로그인() {
        givenClaims("legacy", JwtProvider.TYPE_REFRESH, "7", null);

        assertRefreshExpired("legacy");
        verifyNoInteractions(refreshTokenStore, userRepository);
    }

    @Test
    void 정지된_계정이면_키를_지우고_거부() {
        givenClaims("t1", JwtProvider.TYPE_REFRESH, "7", "sid-a");
        User user = activeUser();
        ReflectionTestUtils.setField(user, "status", UserStatus.SUSPENDED);
        given(userRepository.findById(7L)).willReturn(Optional.of(user));

        assertRefreshExpired("t1");
        verify(refreshTokenStore).delete(7L);
    }

    @Test
    void 최신_토큰이면_교체하고_새_Refresh_를_쿠키로() {
        givenActiveRefresh("t1");
        given(refreshTokenStore.rotate(7L, "sid-a", "t1", "t2", 1_209_600_000L)).willReturn(RotateResult.ROTATED);

        var result = authService.refresh("t1");

        assertThat(result.body().accessToken()).isEqualTo("access");
        assertThat(result.refreshToken()).isEqualTo("t2");
    }

    @Test
    void 다른_탭이_방금_교체했으면_Access_만_주고_쿠키는_그대로() {
        givenActiveRefresh("t1");
        given(refreshTokenStore.rotate(7L, "sid-a", "t1", "t2", 1_209_600_000L))
                .willReturn(RotateResult.RECENTLY_ROTATED);

        var result = authService.refresh("t1");

        assertThat(result.body().accessToken()).isEqualTo("access");
        assertThat(result.refreshToken()).isNull(); // 컨트롤러가 Set-Cookie 를 안 보냄
        verify(refreshTokenStore, never()).delete(any());
    }

    @Test
    void 다른_기기에서_새로_로그인했으면_거절만_하고_새_기기는_그대로() {
        givenActiveRefresh("t1");
        given(refreshTokenStore.rotate(7L, "sid-a", "t1", "t2", 1_209_600_000L))
                .willReturn(RotateResult.OTHER_SESSION);

        assertRefreshExpired("t1");
        verify(refreshTokenStore, never()).delete(any()); // 원래 버그: 여기서 지워서 새 기기까지 로그아웃됐음
    }

    @Test
    void 같은_기기의_오래된_토큰이면_탈취_의심으로_거절_삭제는_Redis_스크립트가_함께_함() {
        givenActiveRefresh("t1");
        given(refreshTokenStore.rotate(7L, "sid-a", "t1", "t2", 1_209_600_000L)).willReturn(RotateResult.MISMATCH);

        assertRefreshExpired("t1");
        verify(refreshTokenStore, never()).delete(any()); // 판단과 삭제를 따로 하면 그사이 새 기기 로그인을 지울 수 있어 스크립트 안에서 처리
    }

    // ===== 로그아웃 (AUTH-03) =====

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
        givenClaims("access", JwtProvider.TYPE_ACCESS, null, null);

        authService.logout("access");

        verifyNoInteractions(refreshTokenStore);
    }

    @Test
    void 세션_번호가_없는_옛_토큰이면_Redis_를_건드리지_않음() {
        givenClaims("legacy", JwtProvider.TYPE_REFRESH, "7", null);

        authService.logout("legacy");

        verifyNoInteractions(refreshTokenStore);
    }

    @Test
    void 로그아웃은_지금_기기의_최신_토큰일_때만_지우는_한_번의_호출로_처리() {
        givenClaims("latest", JwtProvider.TYPE_REFRESH, "7", "sid-a");

        authService.logout("latest");

        verify(refreshTokenStore).deleteIfCurrent(7L, "sid-a", "latest"); // 확인+삭제를 Redis 안에서 한 번에
        verify(refreshTokenStore, never()).delete(any());
    }

    @Test
    void 옛_토큰이나_밀려난_기기의_토큰이면_지금_기기를_지우지_않음() {
        givenClaims("old", JwtProvider.TYPE_REFRESH, "7", "sid-a");
        given(refreshTokenStore.deleteIfCurrent(7L, "sid-a", "old")).willReturn(false); // 스크립트가 지금 기기 토큰이 아니라고 판단

        authService.logout("old");

        verify(refreshTokenStore, never()).delete(any());
    }

    // ===== 도우미 =====

    /** 토큰을 해석하면 이 type·subject·sid 가 나오도록 설정 */
    private void givenClaims(String token, String type, String subject, String sessionId) {
        Claims claims = mock(Claims.class);
        given(claims.get("type", String.class)).willReturn(type);
        if (subject != null) {
            given(claims.getSubject()).willReturn(subject);
        }
        if (JwtProvider.TYPE_REFRESH.equals(type)) {
            given(claims.get(JwtProvider.CLAIM_SESSION_ID, String.class)).willReturn(sessionId);
        }
        given(jwtProvider.parse(token)).willReturn(claims);
    }

    /** 활성 사용자 7번의 세션 sid-a Refresh 토큰. 새로 만들 토큰은 access / t2 */
    private void givenActiveRefresh(String token) {
        givenClaims(token, JwtProvider.TYPE_REFRESH, "7", "sid-a");
        given(userRepository.findById(7L)).willReturn(Optional.of(activeUser()));
        given(jwtProvider.createAccessToken(7L, "USER", "sid-a")).willReturn("access");
        given(jwtProvider.createRefreshToken(7L, "USER", "sid-a")).willReturn("t2");
        given(jwtProvider.getRefreshExpirationMs()).willReturn(1_209_600_000L);
    }

    private User activeUser() {
        return User.builder().email("a@test.com").passwordHash("hash").name("테스트").build();
    }

    private void assertRefreshExpired(String token) {
        assertThatThrownBy(() -> authService.refresh(token))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.AUTH_REFRESH_EXPIRED);
    }
}
