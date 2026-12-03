package com.safesiren.backend.global.security;

import com.safesiren.backend.auth.service.RefreshTokenStore;
import com.safesiren.backend.user.entity.UserRole;
import com.safesiren.backend.user.repository.UserRepository;
import java.util.Date;
import java.util.Optional;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * Access 토큰이 "지금도" 쓸 수 있는지 확인한다. (JwtAuthenticationFilter 가 요청마다 호출)
 * 토큰 서명이 맞아도 아래 경우는 빈 값을 돌려줘 인증하지 않는다 → 보호된 API 는 401.
 * - 이 토큰이 발급된 뒤에 로그아웃함 (Redis logout:{userId})
 * - 탈퇴(deleted_at)했거나 정지(SUSPENDED)됨 (DB)
 * 권한도 토큰에 적힌 값이 아니라 DB 의 지금 값을 돌려준다 → ADMIN→USER 강등이 바로 반영된다.
 */
@Component
@RequiredArgsConstructor
public class AccessTokenChecker {

    private final UserRepository userRepository;
    private final RefreshTokenStore refreshTokenStore;

    public Optional<UserRole> currentRole(Long userId, Date issuedAt) {
        Long loggedOutAt = refreshTokenStore.loggedOutAt(userId);
        if (loggedOutAt != null
                && (issuedAt == null || issuedAt.toInstant().getEpochSecond() <= loggedOutAt)) {
            return Optional.empty(); // 로그아웃 이전(같은 초 포함)에 발급된 토큰
        }
        return userRepository.findActiveRoleById(userId);
    }
}
