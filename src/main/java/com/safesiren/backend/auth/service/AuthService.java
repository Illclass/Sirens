package com.safesiren.backend.auth.service;

import com.safesiren.backend.auth.dto.LoginRequest;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserStatus;
import com.safesiren.backend.user.repository.UserRepository;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 로그인(AUTH-01), 토큰 재발급(AUTH-02), 로그아웃(AUTH-03)의 비즈니스 로직 */
@Service
@RequiredArgsConstructor
public class AuthService {

    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtProvider jwtProvider;
    private final RefreshTokenStore refreshTokenStore;

    /** 발급한 Access/Refresh 토큰 한 쌍 */
    public record TokenPair(String accessToken, String refreshToken) {
    }

    /**
     * 로그인: 계정 확인 → 비밀번호 확인 → 정지 여부 확인 → 토큰 발급.
     * 계정이 없거나 비밀번호가 틀려도 같은 에러를 줘서 어느 쪽이 틀렸는지 알 수 없게 한다.
     */
    @Transactional // lastLoginAt 변경이 DB 에 반영되도록
    public TokenPair login(LoginRequest req) {
        User user = userRepository.findByEmailAndDeletedAtIsNull(req.email()) // 탈퇴 계정 제외
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_LOGIN_FAILED));

        if (!passwordEncoder.matches(req.password(), user.getPasswordHash())) {
            throw new BusinessException(ErrorCode.AUTH_LOGIN_FAILED);
        }
        if (user.getStatus() == UserStatus.SUSPENDED) {
            throw new BusinessException(ErrorCode.USER_SUSPENDED);
        }

        user.updateLastLogin();
        return issueTokens(user.getId(), user.getRole().name());
    }

    /**
     * 토큰 재발급(로테이션): 쿠키의 Refresh 토큰을 검증하고
     * 새 Access + 새 Refresh 를 발급한다. 이전 Refresh 는 Redis 값이 덮어써져 사용 불가가 된다.
     */
    public TokenPair refresh(String refreshToken) {
        if (refreshToken == null) { // 쿠키 없음
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        Claims claims;
        try {
            claims = jwtProvider.parse(refreshToken); // 서명·만료 검증
        } catch (JwtException | IllegalArgumentException e) {
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        Long userId = Long.valueOf(claims.getSubject());
        if (!refreshTokenStore.matches(userId, refreshToken)) { // 폐기됐거나 이미 새 토큰으로 교체됨
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }
        return issueTokens(userId, claims.get("role", String.class));
    }

    /** 로그아웃: Redis 의 Refresh 토큰을 삭제해 더 이상 재발급할 수 없게 한다. */
    public void logout(Long userId) {
        refreshTokenStore.delete(userId);
    }

    /** Access/Refresh 를 만들고 Refresh 해시를 Redis 에 저장 */
    private TokenPair issueTokens(Long userId, String role) {
        String access = jwtProvider.createAccessToken(userId, role);
        String refresh = jwtProvider.createRefreshToken(userId, role);
        refreshTokenStore.save(userId, refresh, jwtProvider.getRefreshExpirationMs());
        return new TokenPair(access, refresh);
    }
}
