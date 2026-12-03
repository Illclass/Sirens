package com.safesiren.backend.auth.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;

/**
 * Refresh 토큰을 Redis 에 보관하는 저장소.
 * 토큰 원문이 아니라 SHA-256 해시를 저장해서, Redis 가 유출돼도 토큰을 그대로 쓸 수 없게 한다.
 * 로그인 1번 = 세션 1개. 세션(기기·브라우저)마다 칸을 따로 둬서 여러 기기에 동시에 로그인할 수 있다.
 * - refresh:{userId}:{sessionId}      → 그 세션의 최신 토큰 해시 (만료시간 = Refresh 토큰 유효기간)
 * - refresh-prev:{userId}:{sessionId} → 방금 교체된 직전 토큰 해시 (30초만 보관: 탭 여러 개가 동시에 재발급할 때용)
 * - logout:{userId}                   → 마지막 로그아웃 시각(초) (만료시간 = Access 토큰 유효기간)
 */
@Component
@RequiredArgsConstructor
public class RefreshTokenStore {

    private static final String PREFIX = "refresh:";
    private static final String PREV_PREFIX = "refresh-prev:";
    private static final String LOGOUT_PREFIX = "logout:";

    /** 직전 토큰을 "방금 교체됨"으로 인정하는 시간 (동시에 출발한 요청의 도착 차이만 덮으면 됨) */
    static final Duration GRACE = Duration.ofSeconds(30);

    /** 재발급 결과 */
    public enum RotateResult {
        ROTATED,          // 최신 토큰이었음 → 새 토큰으로 교체함
        RECENTLY_ROTATED, // 30초 안에 다른 요청이 이미 교체한 직전 토큰 → 교체 안 함
        MISMATCH          // 그 밖의 옛 토큰 또는 없는 세션 → 탈취 의심
    }

    /**
     * 비교와 교체를 Redis 안에서 한 번에 실행 (두 요청이 같은 순간에 와도 하나만 교체에 성공)
     * KEYS[1]=최신 칸, KEYS[2]=직전 칸 / ARGV[1]=보낸 토큰 해시, ARGV[2]=새 토큰 해시, ARGV[3]=유효기간(ms), ARGV[4]=GRACE(ms)
     * 반환: 1=교체함, 2=직전 토큰, 0=불일치
     */
    private static final RedisScript<Long> ROTATE_SCRIPT = new DefaultRedisScript<>("""
            local cur = redis.call('GET', KEYS[1])
            if cur == ARGV[1] then
              redis.call('SET', KEYS[1], ARGV[2], 'PX', ARGV[3])
              redis.call('SET', KEYS[2], ARGV[1], 'PX', ARGV[4])
              return 1
            end
            if redis.call('GET', KEYS[2]) == ARGV[1] then
              return 2
            end
            return 0
            """, Long.class);

    private final StringRedisTemplate redis;

    /** 로그인: 새 세션 칸에 저장 */
    public void save(Long userId, String sessionId, String token, long ttlMs) {
        redis.opsForValue().set(key(userId, sessionId), sha256(token), Duration.ofMillis(ttlMs));
    }

    /** 재발급: 보낸 토큰이 최신이면 새 토큰으로 교체 (결과는 RotateResult) */
    public RotateResult rotate(Long userId, String sessionId, String oldToken, String newToken, long ttlMs) {
        Long result = redis.execute(ROTATE_SCRIPT,
                List.of(key(userId, sessionId), prevKey(userId, sessionId)),
                sha256(oldToken), sha256(newToken), String.valueOf(ttlMs), String.valueOf(GRACE.toMillis()));
        if (result == null || result == 0L) {
            return RotateResult.MISMATCH;
        }
        return result == 1L ? RotateResult.ROTATED : RotateResult.RECENTLY_ROTATED;
    }

    /** 로그아웃: 보낸 토큰이 그 세션의 최신 토큰인지 확인 */
    public boolean matches(Long userId, String sessionId, String token) {
        String saved = redis.opsForValue().get(key(userId, sessionId));
        return saved != null && saved.equals(sha256(token));
    }

    /** 그 세션만 삭제 (로그아웃·탈취 의심·탈퇴/정지). 다른 기기의 세션은 그대로 */
    public void delete(Long userId, String sessionId) {
        redis.delete(List.of(key(userId, sessionId), prevKey(userId, sessionId)));
    }

    /**
     * 로그아웃 시각 기록. 이 시각 이전에 발급된 Access 토큰은 필터에서 거부된다.
     * Access 토큰은 ttlMs 가 지나면 어차피 만료되므로 그 뒤에는 기록도 필요 없다.
     */
    public void markLoggedOut(Long userId, long ttlMs) {
        redis.opsForValue().set(LOGOUT_PREFIX + userId,
                String.valueOf(Instant.now().getEpochSecond()), Duration.ofMillis(ttlMs));
    }

    /** 마지막 로그아웃 시각(초). 기록이 없으면 null */
    public Long loggedOutAt(Long userId) {
        String saved = redis.opsForValue().get(LOGOUT_PREFIX + userId);
        return saved == null ? null : Long.valueOf(saved);
    }

    private static String key(Long userId, String sessionId) {
        return PREFIX + userId + ":" + sessionId;
    }

    private static String prevKey(Long userId, String sessionId) {
        return PREV_PREFIX + userId + ":" + sessionId;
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
