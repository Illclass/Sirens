package com.safesiren.backend.global.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * Actuator 보안 규칙 테스트 (실제 Actuator 엔드포인트를 띄워서 확인)
 * - health·prometheus 만 인증 없이 열림 (쿠버네티스 헬스체크·프로메테우스 수집)
 * - 그 밖의 /actuator/** 는 로그인해도 막힘 (denyAll)
 */
@SpringBootTest
@AutoConfigureMockMvc
@AutoConfigureObservability // 테스트에선 지표 내보내기가 기본으로 꺼져 있어 prometheus 가 404 → 실제 서버처럼 켬
@ActiveProfiles("test")
class ActuatorSecurityTest {

    @Autowired
    private MockMvc mockMvc;

    @ParameterizedTest
    @ValueSource(strings = {"/actuator/health", "/actuator/health/liveness", "/actuator/health/readiness"})
    void health_는_인증_없이_열림(String path) throws Exception {
        // 테스트 환경엔 Redis 등이 없을 수 있어 DOWN(503)일 수도 있음 → 보안에 막히지만 않으면 됨
        int status = mockMvc.perform(get(path)).andReturn().getResponse().getStatus();
        assertThat(status).isNotIn(401, 403);
    }

    @Test
    void prometheus_는_인증_없이_200() throws Exception {
        mockMvc.perform(get("/actuator/prometheus"))
                .andExpect(status().isOk());
    }

    @ParameterizedTest
    @ValueSource(strings = {"/actuator", "/actuator/info", "/actuator/env", "/actuator/heapdump"})
    void 그_밖의_Actuator_는_인증_없으면_401(String path) throws Exception {
        mockMvc.perform(get(path))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 그_밖의_Actuator_는_관리자로_로그인해도_403() throws Exception {
        var admin = new UsernamePasswordAuthenticationToken(
                1L, null, List.of(new SimpleGrantedAuthority("ROLE_ADMIN")));

        mockMvc.perform(get("/actuator/env").with(authentication(admin)))
                .andExpect(status().isForbidden());
    }
}
