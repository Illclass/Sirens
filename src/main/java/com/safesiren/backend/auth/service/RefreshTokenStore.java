package com.safesiren.backend.auth.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.HexFormat;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

/**
 * Refresh 토큰을 Redis 에 보관하는 저장소.
 * 토큰 원문이 아니라 SHA-256 해시를 저장해서, Redis 가 유출돼도 토큰을 그대로 쓸 수 없게 한다.
 * 키: refresh:{userId} → 값: 토큰 해시 (만료시간 = Refresh 토큰 유효기간)
 */
@Component
@RequiredArgsConstructor
public class RefreshTokenStore {

    private static final String PREFIX = "refresh:";
    private final StringRedisTemplate redis;

    /** 저장 (같은 유저의 기존 값은 덮어써지므로 이전 토큰은 자동 폐기된다) */
    public void save(Long userId, String token, long ttlMs) {
        redis.opsForValue().set(PREFIX + userId, sha256(token), Duration.ofMillis(ttlMs));
    }

    /** 클라이언트가 보낸 토큰이 저장된 최신 토큰과 같은지 확인 */
    public boolean matches(Long userId, String token) {
        String saved = redis.opsForValue().get(PREFIX + userId);
        return saved != null && saved.equals(sha256(token));
    }

    /** 삭제 (로그아웃/탈퇴 시 토큰 폐기) */
    public void delete(Long userId) {
        redis.delete(PREFIX + userId);
    }

    private String sha256(String value) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
