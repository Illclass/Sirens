package com.safesiren.backend.global.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.auth.service.RefreshTokenStore;
import com.safesiren.backend.user.entity.UserRole;
import com.safesiren.backend.user.repository.UserRepository;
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

    @Test
    void 지금_로그인된_기기의_토큰이면_DB_의_지금_권한() {
        given(refreshTokenStore.currentSessionId(7L)).willReturn("sid-a");
        given(userRepository.findActiveRoleById(7L)).willReturn(Optional.of(UserRole.USER));

        assertThat(checker.currentRole(7L, "sid-a")).contains(UserRole.USER);
    }

    @Test
    void 다른_기기에서_새로_로그인했으면_DB_를_보지_않고_거부() {
        given(refreshTokenStore.currentSessionId(7L)).willReturn("sid-b");

        assertThat(checker.currentRole(7L, "sid-a")).isEmpty();
        verifyNoInteractions(userRepository);
    }

    @Test
    void 로그아웃해서_세션이_없으면_거부() {
        given(refreshTokenStore.currentSessionId(7L)).willReturn(null);

        assertThat(checker.currentRole(7L, "sid-a")).isEmpty();
        verifyNoInteractions(userRepository);
    }

    @Test
    void 세션_번호가_없는_옛_토큰이면_거부() {
        assertThat(checker.currentRole(7L, null)).isEmpty();
        verifyNoInteractions(refreshTokenStore, userRepository);
    }

    @Test
    void 탈퇴_정지_계정이면_빈_값() {
        given(refreshTokenStore.currentSessionId(7L)).willReturn("sid-a");
        given(userRepository.findActiveRoleById(7L)).willReturn(Optional.empty()); // 쿼리가 걸러냄

        assertThat(checker.currentRole(7L, "sid-a")).isEmpty();
    }
}
