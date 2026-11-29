package com.safesiren.backend.content.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.service.ContentRelatedService;
import com.safesiren.backend.content.service.ContentService;
import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * CONTENT-01 컨트롤러 테스트 (DB 없이 웹 계층만)
 * - 로그인 필요: 토큰 없으면 401
 * - date 형식이 틀리면 400 COMMON_VALIDATION
 * - 맞는 date 는 LocalDate 로 바뀌어 Service 에 전달
 */
@WebMvcTest(ContentController.class) // 이 컨트롤러만 띄움 (Service·DB 는 안 띄움)
@Import(SecurityConfig.class) // 실제 보안 규칙으로 검사
@ActiveProfiles("test") // application-test.yml 사용
class ContentControllerTest {

    private static final String URL = "/api/contents";

    @Autowired
    private MockMvc mockMvc; // 가짜 HTTP 요청을 보내는 도구

    @MockBean
    private ContentService contentService; // 가짜 Service

    @MockBean
    private ContentRelatedService contentRelatedService; // 같은 컨트롤러가 필요로 해서 가짜로 등록

    @MockBean
    private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 해서 가짜로 등록

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL).param("date", "2026-10-07"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(contentService);
    }

    /** 틀린 형식 여러 개를 한 번에 검사 (@ValueSource 의 값마다 테스트가 1번씩 돎) */
    @ParameterizedTest
    @ValueSource(strings = { "2026-13-01", "20261007", "2026-10-7", "2026/10/07", "abc" })
    void date_형식이_틀리면_400(String badDate) throws Exception {
        mockMvc.perform(get(URL).param("date", badDate).with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value("date")); // 어떤 값이 틀렸는지
        verifyNoInteractions(contentService); // 400 이면 Service 까지 안 감
    }

    @Test
    void date_가_맞으면_200_이고_LocalDate_로_Service_에_전달() throws Exception {
        given(contentService.getContents(any(), any(), any(), anyInt(), anyInt())).willReturn(emptyResponse());

        mockMvc.perform(get(URL).param("date", "2026-10-07").param("size", "100").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.items").isArray())
                .andExpect(jsonPath("$.data.countByType.NEWS").value(0));

        verify(contentService).getContents(isNull(), isNull(), eq(LocalDate.of(2026, 10, 7)), eq(1), eq(100));
    }

    @Test
    void date_가_없으면_null_로_전달_기존과_같음() throws Exception {
        given(contentService.getContents(any(), any(), any(), anyInt(), anyInt())).willReturn(emptyResponse());

        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isOk());

        verify(contentService).getContents(isNull(), isNull(), isNull(), eq(1), eq(10)); // 기본 page 1, size 10
    }

    /** 빈 응답 (4종 건수 0) */
    private static ContentListResponse emptyResponse() {
        return new ContentListResponse(
                new PageResponse<>(List.of(), 1, 10, 0, 0),
                Map.of(ContentType.NEWS, 0L, ContentType.LAW, 0L, ContentType.SIREN, 0L, ContentType.MOEL, 0L));
    }
}