package com.safesiren.backend.news.controller;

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
import com.safesiren.backend.news.dto.NewsDetailResponse;
import com.safesiren.backend.news.service.NewsService;
import java.time.OffsetDateTime;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** CONTENT-03 컨트롤러 테스트: 401, 404, 응답 JSON 모양(source·domains 없음) */
@WebMvcTest(NewsController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class NewsControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private NewsService newsService;
    @MockBean private JwtProvider jwtProvider;
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get("/api/news/601"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
    }

    @Test
    void 없는_뉴스면_404() throws Exception {
        given(newsService.getNews(9999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get("/api/news/9999").with(user("1").roles("USER")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }

    @Test
    void 명세의_필드로_내려가고_source_domains_는_없음() throws Exception {
        given(newsService.getNews(601L)).willReturn(new NewsDetailResponse(
                601L, "제목", null, OffsetDateTime.parse("2026-11-09T08:15:00+09:00"),
                "요약", null, null, "https://www.lawtimes.co.kr/1"));

        mockMvc.perform(get("/api/news/601").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.contentDate").value("2026-11-09T08:15:00+09:00"))
                .andExpect(jsonPath("$.data.summary").value("요약"))
                .andExpect(jsonPath("$.data.sourceUrl").value("https://www.lawtimes.co.kr/1"))
                .andExpect(jsonPath("$.data.source").doesNotExist()) // 명세에서 지운 필드
                .andExpect(jsonPath("$.data.domains").doesNotExist());
    }
}
