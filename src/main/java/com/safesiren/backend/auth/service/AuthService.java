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
import com.safesiren.backend.auth.dto.LoginResponse;
import com.safesiren.backend.auth.dto.TokenResponse;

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

    /** 컨트롤러가 본문(body)과 Refresh 쿠키 값을 함께 받기 위한 결과 묶음 */
    public record LoginResult(LoginResponse body, String refreshToken) {
    }

    public record RefreshResult(TokenResponse body, String refreshToken) {
    }

    /**
     * 로그인: 계정 확인 → 비밀번호 확인 → 정지 여부 확인 → 토큰 발급.
     * 계정이 없거나 비밀번호가 틀려도 같은 에러를 줘서 어느 쪽이 틀렸는지 알 수 없게 한다.
     */
    @Transactional // lastLoginAt 반영 + LAZY team 조회
    public LoginResult login(LoginRequest req) {
        User user = userRepository.findByEmailAndDeletedAtIsNull(req.email()) // 탈퇴 계정 제외
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_LOGIN_FAILED));

        if (!passwordEncoder.matches(req.password(), user.getPasswordHash())) {
            throw new BusinessException(ErrorCode.AUTH_LOGIN_FAILED);
        }
        if (user.getStatus() == UserStatus.SUSPENDED) {
            throw new BusinessException(ErrorCode.USER_SUSPENDED);
        }

        user.updateLastLogin();

        TokenPair tokens = issueTokens(user.getId(), user.getRole().name());

        var team = user.getTeam(); // 팀이 없을 수 있음
        var domain = user.getWorkDomain(); // 담당 분야가 없을 수 있음
        var summary = new LoginResponse.UserSummary(
                user.getId(),
                user.getName(),
                user.getEmail(),
                user.getRole().name(),
                domain == null ? null : domain.getCode(),
                domain == null ? null : domain.getName(),
                team == null ? null : team.getId(),
                team == null ? null : team.getName());

        return new LoginResult(
                new LoginResponse(tokens.accessToken(), accessExpiresInSeconds(), summary),
                tokens.refreshToken());
    }

    /**
     * 토큰 재발급(로테이션): 쿠키의 Refresh 토큰을 검증하고
     * 새 Access + 새 Refresh 를 발급한다. 이전 Refresh 는 Redis 값이 덮어써져 사용 불가가 된다.
     */
    public RefreshResult refresh(String refreshToken) {
        if (refreshToken == null) { // 쿠키 없음
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        Claims claims;
        try {
            claims = jwtProvider.parse(refreshToken); // 서명·만료 검증
        } catch (JwtException | IllegalArgumentException e) {
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        // Refresh 토큰이 아니면(예: Access 토큰) Redis 를 건드리지 않고 바로 거부
        if (!JwtProvider.TYPE_REFRESH.equals(claims.get("type", String.class))) {
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        Long userId = Long.valueOf(claims.getSubject());

        // 이미 폐기됐거나 교체된 토큰 → 탈취 의심: 이 사용자의 Refresh 키를 제거 (명세)
        if (!refreshTokenStore.matches(userId, refreshToken)) {
            refreshTokenStore.delete(userId);
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        // 탈퇴·정지 계정은 재발급 불가, role 은 DB 최신값 사용
        User user = userRepository.findById(userId)
                .filter(u -> u.getDeletedAt() == null && u.getStatus() == UserStatus.ACTIVE)
                .orElseThrow(() -> {
                    refreshTokenStore.delete(userId);
                    return new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
                });

        TokenPair tokens = issueTokens(userId, user.getRole().name());
        return new RefreshResult(
                new TokenResponse(tokens.accessToken(), accessExpiresInSeconds()),
                tokens.refreshToken());
    }

    /**
     * 로그아웃: 쿠키의 Refresh 토큰이 지금 저장된 최신 토큰이면 Redis 에서 삭제한다.
     * 명세상 항상 204 이므로 어떤 경우에도 예외를 던지지 않는다.
     * - 쿠키 없음 / 만료·위조 / Access 토큰 → 지울 것이 없으므로 그냥 끝냄 (만료됐으면 Redis 키도 TTL 로 이미 사라짐)
     * - 이미 교체된 옛 토큰 → 지우지 않음 (옛 토큰으로 지금 로그인된 세션을 끊지 못하게)
     */
    public void logout(String refreshToken) {
        if (refreshToken == null || refreshToken.isBlank()) {
            return;
        }

        Claims claims;
        try {
            claims = jwtProvider.parse(refreshToken); // 서명·만료 검증
        } catch (JwtException | IllegalArgumentException e) {
            return;
        }
        if (!JwtProvider.TYPE_REFRESH.equals(claims.get("type", String.class))) {
            return;
        }

        Long userId = Long.valueOf(claims.getSubject());
        if (refreshTokenStore.matches(userId, refreshToken)) {
            refreshTokenStore.delete(userId);
            // 이미 나간 Access 토큰도 만료 전까지 못 쓰게 로그아웃 시각을 남김
            refreshTokenStore.markLoggedOut(userId, jwtProvider.getAccessExpirationMs());
        }
    }

    /** Access/Refresh 를 만들고 Refresh 해시를 Redis 에 저장 */
    private TokenPair issueTokens(Long userId, String role) {
        String access = jwtProvider.createAccessToken(userId, role);
        String refresh = jwtProvider.createRefreshToken(userId, role);
        refreshTokenStore.save(userId, refresh, jwtProvider.getRefreshExpirationMs());
        return new TokenPair(access, refresh);
    }

    /** 명세: expiresIn 은 초 단위(30분 = 1800) */
    private long accessExpiresInSeconds() {
        return jwtProvider.getAccessExpirationMs() / 1000;
    }

}
