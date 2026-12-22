package com.safesiren.backend.global.security;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

/** JWT 만들기·읽기 테스트 (진짜 JwtProvider, 가짜 객체 없음) */
class JwtProviderTest {

    private final JwtProvider provider = new JwtProvider(
            "test-secret-key-for-jwt-provider-test-0123456789", 1_800_000L, 1_209_600_000L);

    @Test
    void 같은_순간에_같은_내용으로_만들어도_토큰은_매번_다름() {
        // 발급 시각이 초 단위라 고유값(jti)이 없으면 같은 1초 안의 재발급 토큰이 이전 토큰과 똑같아짐
        String first = provider.createRefreshToken(7L, "USER", "sid-a");
        String second = provider.createRefreshToken(7L, "USER", "sid-a");

        assertThat(first).isNotEqualTo(second);
        assertThat(provider.parse(first).getId()).isNotBlank();
    }

    @Test
    void Access_Refresh_모두_세션번호와_종류가_들어감() {
        var access = provider.parse(provider.createAccessToken(7L, "ADMIN", "sid-a"));
        var refresh = provider.parse(provider.createRefreshToken(7L, "ADMIN", "sid-a"));

        assertThat(access.get(JwtProvider.CLAIM_SESSION_ID, String.class)).isEqualTo("sid-a");
        assertThat(access.get("type", String.class)).isEqualTo(JwtProvider.TYPE_ACCESS);
        assertThat(refresh.get(JwtProvider.CLAIM_SESSION_ID, String.class)).isEqualTo("sid-a");
        assertThat(refresh.get("type", String.class)).isEqualTo(JwtProvider.TYPE_REFRESH);
        assertThat(access.getSubject()).isEqualTo("7");
    }
}
