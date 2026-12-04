package com.safesiren.backend.siren.controller;

import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.siren.dto.SirenDetailResponse;
import com.safesiren.backend.siren.service.SirenService;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** CONTENT-02 컨트롤러 테스트: 401, 404, 응답 JSON 모양(contentDate 있음, publishedDate·domains 없음) */
@WebMvcTest(SirenController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class SirenControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private SirenService sirenService;
    @MockBean private JwtProvider jwtProvider;
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get("/api/sirens/501"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
    }

    @Test
    void 없는_사이렌이면_404() throws Exception {
        given(sirenService.getSiren(9999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get("/api/sirens/9999").with(user("1").roles("USER")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }

    @Test
    void contentDate_로_내려가고_publishedDate_domains_는_없음() throws Exception {
        given(sirenService.getSiren(501L)).willReturn(new SirenDetailResponse(
                501L, "아산 데크플레이트 붕괴 추락", OffsetDateTime.parse("2026-11-09T08:00:00+09:00"),
                null, "판이 이탈하며 추락", LocalDate.of(2026, 11, 9), LocalTime.of(7, 50),
                "충남 아산시", "건설업", "추락", "데크플레이트",
                "https://s3/sirens/501.jpg", "https://portal.kosha.or.kr/poster.jpg",
                List.of("안전방망 설치")));

        mockMvc.perform(get("/api/sirens/501").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.contentDate").value("2026-11-09T08:00:00+09:00"))
                .andExpect(jsonPath("$.data.accidentTime").value("07:50:00"))
                .andExpect(jsonPath("$.data.preventionMeasures[0]").value("안전방망 설치"))
                .andExpect(jsonPath("$.data.publishedDate").doesNotExist()) // contentDate 로 바뀜
                .andExpect(jsonPath("$.data.domains").doesNotExist()); // 명세에서 지운 필드
    }
}