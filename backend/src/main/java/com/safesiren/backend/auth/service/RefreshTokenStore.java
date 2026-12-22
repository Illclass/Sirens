package com.safesiren.backend.auth.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.HexFormat;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;

/**
 * Refresh 토큰을 Redis 에 보관하는 저장소. 한 계정은 한 기기에서만 로그인한다.
 * 토큰 원문이 아니라 SHA-256 해시를 저장해서, Redis 가 유출돼도 토큰을 그대로 쓸 수 없게 한다.
 * - refresh:{userId}      → "{sessionId}:{토큰 해시}" (지금 로그인된 기기 1개, 만료시간 = Refresh 토큰 유효기간)
 * - refresh-prev:{userId} → 방금 교체된 직전 값 (30초만 보관: 같은 기기의 탭 여러 개가 동시에 재발급할 때용)
 * 다른 기기에서 로그인하면 refresh:{userId} 가 새 세션으로 덮어써져 이전 기기는 로그아웃된다.
 */
@Component
@RequiredArgsConstructor
public class RefreshTokenStore {

    private static final String PREFIX = "refresh:";
    private static final String PREV_PREFIX = "refresh-prev:";

    /** 직전 토큰을 "방금 교체됨"으로 인정하는 시간 (동시에 출발한 요청의 도착 차이만 덮으면 됨) */
    static final Duration GRACE = Duration.ofSeconds(30);

    /** 재발급 결과 */
    public enum RotateResult {
        ROTATED,          // 최신 토큰이었음 → 새 토큰으로 교체함
        RECENTLY_ROTATED, // 30초 안에 같은 기기의 다른 탭이 이미 교체한 직전 토큰 → 교체 안 함
        OTHER_SESSION,    // 다른 기기에서 새로 로그인했거나 로그아웃됨 → 거절만 (지금 세션은 건드리지 않음)
        MISMATCH          // 같은 기기인데 오래된 토큰 → 탈취 의심 (스크립트 안에서 바로 삭제함)
    }

    /**
     * 비교와 교체를 Redis 안에서 한 번에 실행 (두 요청이 같은 순간에 와도 하나만 교체에 성공)
     * KEYS[1]=지금 값, KEYS[2]=직전 값
     * ARGV[1]="sid:보낸 토큰 해시", ARGV[2]="sid:새 토큰 해시", ARGV[3]=유효기간(ms), ARGV[4]=GRACE(ms), ARGV[5]=sid
     * 반환: 1=교체함, 2=직전 토큰, 3=다른 세션(또는 세션 없음), 0=같은 세션의 오래된 토큰(→ 바로 삭제)
     * 순서가 중요: "다른 세션인가"를 직전 토큰 비교보다 먼저 본다. 다른 기기가 막 로그인한 순간에
     * 남아 있던 직전 값과 맞더라도 "탭 동시 재발급"으로 잘못 보지 않게 하기 위함.
     * 탈취 의심 삭제도 스크립트 안에서 해서, 판단과 삭제 사이에 다른 기기가 로그인해도 그 세션을 지우지 않는다.
     */
    private static final RedisScript<Long> ROTATE_SCRIPT = new DefaultRedisScript<>("""
            local cur = redis.call('GET', KEYS[1])
            if cur == ARGV[1] then
              redis.call('SET', KEYS[1], ARGV[2], 'PX', ARGV[3])
              redis.call('SET', KEYS[2], ARGV[1], 'PX', ARGV[4])
              return 1
            end
            local prefix = ARGV[5] .. ':'
            if not cur or string.sub(cur, 1, #prefix) ~= prefix then
              return 3
            end
            if redis.call('GET', KEYS[2]) == ARGV[1] then
              return 2
            end
            redis.call('DEL', KEYS[1], KEYS[2])
            return 0
            """, Long.class);

    /**
     * 로그아웃: 보낸 토큰이 지금 기기의 것이면 삭제 (확인과 삭제를 한 번에)
     * - 지금 값과 같음 → 삭제
     * - 같은 기기(sid 같음)이고 30초 안의 직전 토큰 → 삭제
     *   (백그라운드 재발급이 T1→T2 로 바꾼 직후 T1 쿠키로 로그아웃해도 세션이 남지 않게. 재발급과 같은 기준)
     * - 그 밖(다른 기기 로그인, 30초 지난 옛 토큰) → 건드리지 않음
     * ARGV[1]="sid:보낸 토큰 해시", ARGV[2]=sid / 반환: 1=삭제함, 0=건드리지 않음
     */
    private static final RedisScript<Long> DELETE_IF_CURRENT_SCRIPT = new DefaultRedisScript<>("""
            local cur = redis.call('GET', KEYS[1])
            if cur == ARGV[1] then
              redis.call('DEL', KEYS[1], KEYS[2])
              return 1
            end
            local prefix = ARGV[2] .. ':'
            if cur and string.sub(cur, 1, #prefix) == prefix and redis.call('GET', KEYS[2]) == ARGV[1] then
              redis.call('DEL', KEYS[1], KEYS[2])
              return 1
            end
            return 0
            """, Long.class);

    private final StringRedisTemplate redis;

    /** 로그인: 이 기기를 "지금 로그인된 기기"로 저장 (이전 기기의 값·직전 값은 덮어쓰거나 지움 → 이전 기기 로그아웃) */
    public void save(Long userId, String sessionId, String token, long ttlMs) {
        redis.opsForValue().set(key(userId), value(sessionId, token), Duration.ofMillis(ttlMs));
        redis.delete(prevKey(userId));
    }

    /** 재발급: 보낸 토큰이 지금 기기의 최신 토큰이면 새 토큰으로 교체 (결과는 RotateResult) */
    public RotateResult rotate(Long userId, String sessionId, String oldToken, String newToken, long ttlMs) {
        Long result = redis.execute(ROTATE_SCRIPT,
                List.of(key(userId), prevKey(userId)),
                value(sessionId, oldToken), value(sessionId, newToken),
                String.valueOf(ttlMs), String.valueOf(GRACE.toMillis()), sessionId);
        if (result == null) {
            return RotateResult.OTHER_SESSION;
        }
        return switch (result.intValue()) {
            case 1 -> RotateResult.ROTATED;
            case 2 -> RotateResult.RECENTLY_ROTATED;
            case 3 -> RotateResult.OTHER_SESSION;
            default -> RotateResult.MISMATCH;
        };
    }

    /** 로그아웃: 보낸 토큰이 지금 기기의 최신(또는 30초 안의 직전) 토큰이면 삭제 (Redis 안에서 한 번에). 삭제했으면 true */
    public boolean deleteIfCurrent(Long userId, String sessionId, String token) {
        Long result = redis.execute(DELETE_IF_CURRENT_SCRIPT,
                List.of(key(userId), prevKey(userId)), value(sessionId, token), sessionId);
        return result != null && result == 1L;
    }

    /** 지금 로그인된 기기의 세션 번호. 로그인 안 됨(또는 옛 형식 값)이면 null — 필터가 요청마다 확인 */
    public String currentSessionId(Long userId) {
        String saved = redis.opsForValue().get(key(userId));
        if (saved == null) {
            return null;
        }
        int colon = saved.indexOf(':');
        return colon < 0 ? null : saved.substring(0, colon);
    }

    /** 삭제 (탈퇴/정지 계정의 재발급 시도) → 그 순간부터 이 계정의 Access 토큰도 모두 막힘 */
    public void delete(Long userId) {
        redis.delete(List.of(key(userId), prevKey(userId)));
    }

    private static String key(Long userId) {
        return PREFIX + userId;
    }

    private static String prevKey(Long userId) {
        return PREV_PREFIX + userId;
    }

    private String value(String sessionId, String token) {
        return sessionId + ":" + sha256(token);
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
