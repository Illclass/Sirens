package com.safesiren.backend.global.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.nio.charset.StandardCharsets;
import java.util.Date;
import javax.crypto.SecretKey;
import lombok.Getter;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class JwtProvider {

    private final SecretKey key;
    @Getter
    private final long accessExpirationMs;
    @Getter
    private final long refreshExpirationMs;

    public JwtProvider(@Value("${jwt.secret}") String secret,
            @Value("${jwt.access-expiration-ms}") long accessExpirationMs,
            @Value("${jwt.refresh-expiration-ms}") long refreshExpirationMs) {
        this.key = Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8));
        this.accessExpirationMs = accessExpirationMs;
        this.refreshExpirationMs = refreshExpirationMs;
    }

    public static final String TYPE_ACCESS = "ACCESS";
    public static final String TYPE_REFRESH = "REFRESH";
    /** Refresh 토큰에만 넣는 세션 번호 (로그인 1번 = 세션 1개, 재발급해도 유지) */
    public static final String CLAIM_SESSION_ID = "sid";

    public String createAccessToken(Long userId, String role) {
        return build(userId, role, accessExpirationMs, TYPE_ACCESS, null);
    }

    public String createRefreshToken(Long userId, String role, String sessionId) {
        return build(userId, role, refreshExpirationMs, TYPE_REFRESH, sessionId);
    }

    private String build(Long userId, String role, long expMs, String type, String sessionId) {
        Date now = new Date();
        var builder = Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("role", role)
                .claim("type", type) // 토큰 종류: ACCESS / REFRESH
                .issuedAt(now)
                .expiration(new Date(now.getTime() + expMs));
        if (sessionId != null) {
            builder.claim(CLAIM_SESSION_ID, sessionId); // Refresh 토큰만
        }
        return builder.signWith(key).compact();
    }

    /** 유효하지 않으면 JwtException(만료 포함)을 던집니다. */
    public Claims parse(String token) {
        return Jwts.parser().verifyWith(key).build()
                .parseSignedClaims(token).getPayload();
    }
}
