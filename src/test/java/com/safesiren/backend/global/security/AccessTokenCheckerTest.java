package com.safesiren.backend.global.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.auth.service.RefreshTokenStore;
import com.safesiren.backend.user.entity.UserRole;
import com.safesiren.backend.user.repository.UserRepository;
import java.util.Date;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class AccessTokenCheckerTest {

    @Mock
    private UserRepository userRepository;

    @Mock
    private RefreshTokenStore refreshTokenStore;

    @InjectMocks
    private AccessTokenChecker checker;

    private static Date atSecond(long epochSecond) {
        return new Date(epochSecond * 1000);
    }

    @Test
    void 로그아웃_기록이_없으면_DB_의_지금_권한() {
        given(refreshTokenStore.loggedOutAt(7L)).willReturn(null);
        given(userRepository.findActiveRoleById(7L)).willReturn(Optional.of(UserRole.USER));

        assertThat(checker.currentRole(7L, atSecond(1_000))).contains(UserRole.USER);
    }

    @Test
    void 로그아웃_이전에_발급된_토큰이면_DB_를_보지_않고_거부() {
        given(refreshTokenStore.loggedOutAt(7L)).willReturn(2_000L);

        assertThat(checker.currentRole(7L, atSecond(1_999))).isEmpty();
        assertThat(checker.currentRole(7L, atSecond(2_000))).isEmpty(); // 같은 초도 거부
        verifyNoInteractions(userRepository);
    }

    @Test
    void 로그아웃_뒤에_다시_로그인해서_받은_토큰은_통과() {
        given(refreshTokenStore.loggedOutAt(7L)).willReturn(2_000L);
        given(userRepository.findActiveRoleById(7L)).willReturn(Optional.of(UserRole.ADMIN));

        assertThat(checker.currentRole(7L, atSecond(2_001))).contains(UserRole.ADMIN);
    }

    @Test
    void 탈퇴_정지_계정이면_빈_값() {
        given(refreshTokenStore.loggedOutAt(7L)).willReturn(null);
        given(userRepository.findActiveRoleById(7L)).willReturn(Optional.empty()); // 쿼리가 걸러냄

        assertThat(checker.currentRole(7L, atSecond(1_000))).isEmpty();
    }
}
