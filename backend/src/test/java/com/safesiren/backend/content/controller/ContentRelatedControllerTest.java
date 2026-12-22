package com.safesiren.backend.content.controller;

import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.content.dto.RelatedContentResponse;
import com.safesiren.backend.content.dto.RelatedLawResponse;
import com.safesiren.backend.content.service.ContentRelatedService;
import com.safesiren.backend.content.service.ContentService;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** CONTENT-06·07 컨트롤러 테스트: 401, 404, 응답 JSON 모양(지운 필드 없음, 연결 종류 있음) */
@WebMvcTest(ContentController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class ContentRelatedControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private ContentService contentService; // ContentController 가 함께 필요로 함
    @MockBean private ContentRelatedService contentRelatedService;
    @MockBean private JwtProvider jwtProvider;
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get("/api/contents/501/related-laws"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
    }

    @Test
    void 없는_소식이면_404() throws Exception {
        given(contentRelatedService.getRelatedContents(9999L))
                .willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get("/api/contents/9999/related-contents").with(user("1").roles("USER")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }

    @Test
    void 연관_법령은_articleTitle_content_sourceUrl_만() throws Exception {
        given(contentRelatedService.getRelatedLaws(501L)).willReturn(List.of(new RelatedLawResponse(
                "산업안전보건기준에 관한 규칙 제42조 (추락의 방지)", "조문 내용", "https://www.law.go.kr/1")));

        mockMvc.perform(get("/api/contents/501/related-laws").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].articleTitle").value("산업안전보건기준에 관한 규칙 제42조 (추락의 방지)"))
                .andExpect(jsonPath("$.data[0].sourceUrl").value("https://www.law.go.kr/1"))
                .andExpect(jsonPath("$.data[0].lawArticleId").doesNotExist()) // 명세에서 지운 필드
                .andExpect(jsonPath("$.data[0].articleNumber").doesNotExist());
    }

    @Test
    void 연관_뉴스는_title_contentDate_sourceUrl_relationType_만() throws Exception {
        given(contentRelatedService.getRelatedContents(501L)).willReturn(List.of(new RelatedContentResponse(
                "아산 데크 붕괴 추락사", OffsetDateTime.parse("2026-11-09T08:15:00+09:00"), "https://news/41", "VERDICT_NEWS")));

        mockMvc.perform(get("/api/contents/501/related-contents").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].title").value("아산 데크 붕괴 추락사"))
                .andExpect(jsonPath("$.data[0].contentDate").value("2026-11-09T08:15:00+09:00"))
                .andExpect(jsonPath("$.data[0].sourceUrl").value("https://news/41"))
                .andExpect(jsonPath("$.data[0].relationType").value("VERDICT_NEWS")) // 판결 보도 구분용으로 다시 추가
                .andExpect(jsonPath("$.data[0].relatedContentId").doesNotExist()) // 명세에서 지운 필드
                .andExpect(jsonPath("$.data[0].relatedContentType").doesNotExist());
    }
}
