package com.safesiren.backend.stats.controller;

import static org.hamcrest.Matchers.nullValue;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Ai;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Breakdowns;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Notable;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Period;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Summary;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Weather;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.WeatherItem;
import com.safesiren.backend.stats.service.FatalAccidentStatsService;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * STATS-01 컨트롤러 테스트 (실제 보안 규칙 적용, 서비스는 가짜)
 * - 로그인 필수 → 토큰 없으면 401
 * - 응답 { data: { …기존 필드, ai, weather } }, 블록이 없으면 ai·weather 는 JSON null
 * - quarter 는 1~4, 밖이면 400
 */
@WebMvcTest(StatsController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class StatsControllerTest {

    private static final String URL = "/api/stats/fatal-accidents";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private FatalAccidentStatsService fatalAccidentStatsService;

    @MockBean
    private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 함
    
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(fatalAccidentStatsService);
    }

    @Test
    void ai_weather_가_data_안에_나간다() throws Exception {
        Ai ai = new Ai(2026, 3,
                List.of("올해 사고사망은 줄었습니다."),
                List.of(new Notable("화재·폭발·파열", "사망이 26명에서 38명으로 늘었습니다.")));
        Weather weather = new Weather(12, List.of(new WeatherItem("heavy_snow", "대설", "창고 지붕 무너짐")));
        given(fatalAccidentStatsService.getFatalAccidents(2026, 3)).willReturn(response(ai, weather));

        mockMvc.perform(get(URL).param("year", "2026").param("quarter", "3").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.summary.accidentCount").value(342)) // 기존 필드 그대로
                .andExpect(jsonPath("$.data.ai.year").value(2026))
                .andExpect(jsonPath("$.data.ai.quarter").value(3))
                .andExpect(jsonPath("$.data.ai.flow[0]").value("올해 사고사망은 줄었습니다."))
                .andExpect(jsonPath("$.data.ai.notable[0].category").value("화재·폭발·파열"))
                .andExpect(jsonPath("$.data.ai.notable[0].text").value("사망이 26명에서 38명으로 늘었습니다."))
                .andExpect(jsonPath("$.data.weather.month").value(12))
                .andExpect(jsonPath("$.data.weather.items[0].code").value("heavy_snow"))
                .andExpect(jsonPath("$.data.weather.items[0].name").value("대설"))
                .andExpect(jsonPath("$.data.weather.items[0].risk").value("창고 지붕 무너짐"));
    }

    @Test
    void 블록이_없으면_ai_weather_는_null() throws Exception {
        given(fatalAccidentStatsService.getFatalAccidents(null, null)).willReturn(response(null, null));

        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.year").value(2026))
                .andExpect(jsonPath("$.data.ai").value(nullValue()))
                .andExpect(jsonPath("$.data.weather").value(nullValue()));
    }

    @Test
    void quarter_범위_밖이면_400() throws Exception {
        mockMvc.perform(get(URL).param("quarter", "5").with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(fatalAccidentStatsService);
    }

    // ===== 도우미 =====

    /** 기존 필드는 작게 채우고 ai·weather 만 바꿔 끼운 응답 */
    private static FatalAccidentStatsResponse response(Ai ai, Weather weather) {
        return new FatalAccidentStatsResponse(
                2026, 3,
                List.of(new Period(2026, List.of(1, 2, 3))),
                new Summary(342, 440, 366, 457),
                new Breakdowns(List.of(), List.of(), List.of(), List.of(), List.of(), List.of()),
                ai, weather);
    }
}