package com.safesiren.backend.auth.service;

import com.safesiren.backend.auth.dto.LoginRequest;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserStatus;
import com.safesiren.backend.user.repository.UserRepository;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import java.util.Locale;
import java.util.UUID;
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
    private final S3UrlService s3UrlService;

    /** 발급한 Access/Refresh 토큰 한 쌍 */
    public record TokenPair(String accessToken, String refreshToken) {
    }

    /** 컨트롤러가 본문(body)과 Refresh 쿠키 값을 함께 받기 위한 결과 묶음 */
    public record LoginResult(LoginResponse body, String refreshToken) {
    }

    /** refreshToken 이 null 이면 쿠키를 바꾸지 않는다 (다른 탭이 방금 교체함) */
    public record RefreshResult(TokenResponse body, String refreshToken) {
    }

    /**
     * 로그인: 계정 확인 → 비밀번호 확인 → 정지 여부 확인 → 토큰 발급.
     * 계정이 없거나 비밀번호가 틀려도 같은 에러를 줘서 어느 쪽이 틀렸는지 알 수 없게 한다.
     */
    @Transactional // lastLoginAt 반영 + LAZY team 조회
    public LoginResult login(LoginRequest req) {
        // 이메일은 대소문자를 구분하지 않음: 앞뒤 공백을 지우고 소문자로 맞춰 찾는다 (DB 에는 소문자로만 저장됨)
        String email = req.email().trim().toLowerCase(Locale.ROOT);
        User user = userRepository.findByEmailAndDeletedAtIsNull(email) // 탈퇴 계정 제외
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_LOGIN_FAILED));

        if (!passwordEncoder.matches(req.password(), user.getPasswordHash())) {
            throw new BusinessException(ErrorCode.AUTH_LOGIN_FAILED);
        }
        if (user.getStatus() == UserStatus.SUSPENDED) {
            throw new BusinessException(ErrorCode.USER_SUSPENDED);
        }

        user.updateLastLogin();

        // 로그인마다 새 세션 번호 → 기기·브라우저마다 Refresh 를 따로 보관 (여러 기기 동시 로그인 가능)
        String sessionId = UUID.randomUUID().toString();
        TokenPair tokens = issueTokens(user.getId(), user.getRole().name(), sessionId);

        var team = user.getTeam(); // 팀이 없을 수 있음
        var domain = user.getWorkDomain(); // 담당 분야가 없을 수 있음
        var summary = new LoginResponse.UserSummary(
                user.getId(),
                user.getName(),
                user.getEmail(),
                user.getRole().name(),
                s3UrlService.presignGet(user.getImageKey()), // 사진 키 → 10분 주소 (없으면 null). AUTH-04 와 같음
                domain == null ? null : domain.getCode(),
                domain == null ? null : domain.getName(),
                team == null ? null : team.getId(),
                team == null ? null : team.getName());

        return new LoginResult(
                new LoginResponse(tokens.accessToken(), accessExpiresInSeconds(), summary),
                tokens.refreshToken());
    }

    /**
     * 토큰 재발급(로테이션): 쿠키의 Refresh 토큰을 검증하고 새 Access + 새 Refresh 를 발급한다.
     * 세션(기기) 단위로 처리하므로 다른 기기의 로그인에는 영향이 없다.
     * - 저장된 최신 토큰 → 교체 (이전 토큰은 30초 동안만 "방금 교체됨"으로 인정)
     * - 30초 안의 직전 토큰 → 다른 탭이 동시에 재발급한 것: 새 Access 만 주고 쿠키는 그대로
     * - 그 밖의 옛 토큰 → 탈취 의심: 이 세션만 삭제 (명세)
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
        String sessionId = claims.get(JwtProvider.CLAIM_SESSION_ID, String.class);
        if (sessionId == null) { // 세션 번호가 생기기 전에 발급된 토큰 → 다시 로그인
            throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
        }

        // 탈퇴·정지 계정은 재발급 불가, role 은 DB 최신값 사용
        User user = userRepository.findById(userId)
                .filter(u -> u.getDeletedAt() == null && u.getStatus() == UserStatus.ACTIVE)
                .orElseThrow(() -> {
                    refreshTokenStore.delete(userId, sessionId);
                    return new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
                });

        String role = user.getRole().name();
        String access = jwtProvider.createAccessToken(userId, role);
        String newRefresh = jwtProvider.createRefreshToken(userId, role, sessionId);
        var body = new TokenResponse(access, accessExpiresInSeconds());

        // 비교와 교체를 Redis 안에서 한 번에 (동시에 와도 하나만 교체 성공)
        return switch (refreshTokenStore.rotate(userId, sessionId, refreshToken, newRefresh,
                jwtProvider.getRefreshExpirationMs())) {
            case ROTATED -> new RefreshResult(body, newRefresh);
            case RECENTLY_ROTATED -> new RefreshResult(body, null);
            case MISMATCH -> {
                refreshTokenStore.delete(userId, sessionId);
                throw new BusinessException(ErrorCode.AUTH_REFRESH_EXPIRED);
            }
        };
    }

    /**
     * 로그아웃: 쿠키의 Refresh 토큰이 그 세션의 최신 토큰이면 그 세션만 삭제한다. (다른 기기는 로그인 유지)
     * 명세상 항상 204 이므로 어떤 경우에도 예외를 던지지 않는다.
     * - 쿠키 없음 / 만료·위조 / Access 토큰 / 세션 번호 없는 옛 토큰 → 지울 것이 없으므로 그냥 끝냄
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
        String sessionId = claims.get(JwtProvider.CLAIM_SESSION_ID, String.class);
        if (sessionId != null && refreshTokenStore.matches(userId, sessionId, refreshToken)) {
            refreshTokenStore.delete(userId, sessionId);
            // 이미 나간 Access 토큰도 만료 전까지 못 쓰게 로그아웃 시각을 남김
            // (사용자 단위라 다른 기기는 401 한 번 → 프론트가 자동 재발급해서 이어짐)
            refreshTokenStore.markLoggedOut(userId, jwtProvider.getAccessExpirationMs());
        }
    }

    /** 로그인 때 Access/Refresh 를 만들고 Refresh 해시를 그 세션 칸에 저장 */
    private TokenPair issueTokens(Long userId, String role, String sessionId) {
        String access = jwtProvider.createAccessToken(userId, role);
        String refresh = jwtProvider.createRefreshToken(userId, role, sessionId);
        refreshTokenStore.save(userId, sessionId, refresh, jwtProvider.getRefreshExpirationMs());
        return new TokenPair(access, refresh);
    }

    /** 명세: expiresIn 은 초 단위(30분 = 1800) */
    private long accessExpiresInSeconds() {
        return jwtProvider.getAccessExpirationMs() / 1000;
    }

}
