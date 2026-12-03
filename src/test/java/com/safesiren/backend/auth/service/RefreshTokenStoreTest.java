package com.safesiren.backend.auth.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.startsWith;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;

import com.safesiren.backend.auth.service.RefreshTokenStore.RotateResult;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.data.redis.core.script.RedisScript;

/**
 * Refresh 저장소 테스트: 키 이름·값 모양과 Lua 결과 해석만 확인 (Redis 없이 가짜 객체로)
 * Lua 스크립트 자체는 로컬 Redis 에서 직접 실행해 1/2/3/0 결과를 확인함
 */
@ExtendWith(MockitoExtension.class)
class RefreshTokenStoreTest {

    @Mock
    private StringRedisTemplate redis;

    @Mock
    private ValueOperations<String, String> values;

    @InjectMocks
    private RefreshTokenStore store;

    @Test
    void 로그인하면_계정당_한_칸에_세션번호와_해시로_저장하고_직전_값은_지움() {
        given(redis.opsForValue()).willReturn(values);

        store.save(7L, "sid-a", "token", 1000L);

        verify(values).set(eq("refresh:7"), startsWith("sid-a:"), eq(Duration.ofMillis(1000L)));
        verify(redis).delete("refresh-prev:7"); // 이전 기기의 직전 토큰이 30초 동안 통하지 않게
    }

    @Test
    void 삭제는_지금_값과_직전_값_둘_다() {
        store.delete(7L);

        verify(redis).delete(List.of("refresh:7", "refresh-prev:7"));
    }

    @Test
    void 지금_기기의_세션번호를_꺼냄() {
        given(redis.opsForValue()).willReturn(values);
        given(values.get("refresh:7")).willReturn("sid-a:abc123");

        assertThat(store.currentSessionId(7L)).isEqualTo("sid-a");
    }

    @Test
    void 로그인_안_됐거나_옛_형식_값이면_세션번호는_null() {
        given(redis.opsForValue()).willReturn(values);
        given(values.get("refresh:7")).willReturn(null, "abc123"); // 첫 번째: 없음, 두 번째: sid 없는 옛 값

        assertThat(store.currentSessionId(7L)).isNull();
        assertThat(store.currentSessionId(7L)).isNull();
    }

    @ParameterizedTest
    @CsvSource({"1, ROTATED", "2, RECENTLY_ROTATED", "3, OTHER_SESSION", "0, MISMATCH"})
    void Lua_결과를_재발급_결과로_바꿈(long luaResult, RotateResult expected) {
        given(redis.execute(any(RedisScript.class), anyList(), any(Object[].class))).willReturn(luaResult);

        assertThat(store.rotate(7L, "sid-a", "old", "new", 1000L)).isEqualTo(expected);
        verify(redis).execute(any(RedisScript.class),
                eq(List.of("refresh:7", "refresh-prev:7")), any(Object[].class));
    }

    @ParameterizedTest
    @CsvSource({"1, true", "0, false"})
    void 로그아웃은_지금_값과_비교해_같을_때만_지우는_스크립트로_처리(long luaResult, boolean expected) {
        given(redis.execute(any(RedisScript.class), anyList(), any(Object[].class))).willReturn(luaResult);

        assertThat(store.deleteIfCurrent(7L, "sid-a", "token")).isEqualTo(expected);
        verify(redis).execute(any(RedisScript.class),
                eq(List.of("refresh:7", "refresh-prev:7")), any(Object[].class));
    }

    @Test
    void Redis_가_null_을_주면_다른_세션으로_보고_지우지_않음() {
        given(redis.execute(any(RedisScript.class), anyList(), any(Object[].class))).willReturn(null);

        assertThat(store.rotate(7L, "sid-a", "old", "new", 1000L)).isEqualTo(RotateResult.OTHER_SESSION);
    }
}
