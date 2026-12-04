package com.safesiren.backend.agent.controller;

import static org.hamcrest.Matchers.nullValue;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.agent.service.AgentBriefingService;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * 에이전트 브리핑 컨트롤러 테스트 (실제 보안 규칙 적용, 서비스는 가짜)
 * - 로그인 필수 → 토큰 없으면 401
 * - date 는 선택, 형식이 틀리면 400
 * - 응답은 { data: { date, status, home, cases, overview } }, 블록 안은 snake_case 그대로
 */
@WebMvcTest(AgentBriefingController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class AgentBriefingControllerTest {

    private static final String URL = "/api/home/agent";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AgentBriefingService agentBriefingService;

    @MockBean
    private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 함

    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    private final ObjectMapper objectMapper = new ObjectMapper();

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(agentBriefingService);
    }

    @Test
    void 날짜를_주면_그날_브리핑을_data_로_줌() throws Exception {
        LocalDate date = LocalDate.of(2026, 11, 18);
        JsonNode home = objectMapper.readTree("""
                {"kind":"HOME_SUMMARY","version":2,"target_date":"2026-11-17","total":13}
                """);
        given(agentBriefingService.getBriefing(date))
                .willReturn(new AgentBriefingResponse(date, AgentBriefingResponse.READY, home, null, null, null));

        mockMvc.perform(get(URL).param("date", "2026-11-18").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.date").value("2026-11-18"))
                .andExpect(jsonPath("$.data.status").value("ready"))
                .andExpect(jsonPath("$.data.home.target_date").value("2026-11-17")) // 블록 안은 snake_case 그대로
                .andExpect(jsonPath("$.data.home.total").value(13))
                .andExpect(jsonPath("$.data.cases").value(nullValue())) // 없는 블록은 null
                .andExpect(jsonPath("$.data.overview").value(nullValue()))
                .andExpect(jsonPath("$.data.weather").value(nullValue()));
    }

    @Test
    void date를_생략하면_null로_서비스_호출() throws Exception {
        LocalDate today = LocalDate.of(2026, 12, 1); // 오늘 계산은 서비스 몫이라 값은 아무거나
        given(agentBriefingService.getBriefing(null))
                .willReturn(new AgentBriefingResponse(today, AgentBriefingResponse.PREPARING, null, null, null, null));

        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isOk());

        verify(agentBriefingService).getBriefing(null);
    }

    @Test
    void date_형식이_틀리면_400() throws Exception {
        mockMvc.perform(get(URL).param("date", "2026-13-40").with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(agentBriefingService);
    }

    @Test
    void 배치_전이면_preparing_과_블록_null() throws Exception {
        LocalDate date = LocalDate.of(2026, 11, 19);
        given(agentBriefingService.getBriefing(date))
                .willReturn(new AgentBriefingResponse(date, AgentBriefingResponse.PREPARING, null, null, null, null));

        mockMvc.perform(get(URL).param("date", "2026-11-19").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("preparing"))
                .andExpect(jsonPath("$.data.home").value(nullValue()))
                .andExpect(jsonPath("$.data.cases").value(nullValue()))
                .andExpect(jsonPath("$.data.overview").value(nullValue()))
                .andExpect(jsonPath("$.data.weather").value(nullValue()));
    }
}