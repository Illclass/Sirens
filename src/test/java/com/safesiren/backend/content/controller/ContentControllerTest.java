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

import com.safesiren.backend.content.dto.ContentCalendarResponse;
import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.service.ContentRelatedService;
import com.safesiren.backend.content.service.ContentService;
import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.exception.ErrorResponse;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import java.time.LocalDate;
import java.time.YearMonth;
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
 * - date·from·to 형식이 틀리면 400 COMMON_VALIDATION
 * - 맞는 date·from·to 는 LocalDate 로 바뀌어 Service 에 전달
 * - Service 가 던진 검증 실패는 fieldErrors 와 함께 400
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
    
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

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
        given(contentService.getContents(any(), any(), any(), any(), any(), anyInt(), anyInt())).willReturn(emptyResponse());

        mockMvc.perform(get(URL).param("date", "2026-10-07").param("size", "100").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.items").isArray())
                .andExpect(jsonPath("$.data.countByType.NEWS").value(0));

        verify(contentService).getContents(isNull(), isNull(), eq(LocalDate.of(2026, 10, 7)), isNull(), isNull(), eq(1), eq(100));
    }

    @Test
    void date_가_없으면_null_로_전달_기존과_같음() throws Exception {
        given(contentService.getContents(any(), any(), any(), any(), any(), anyInt(), anyInt())).willReturn(emptyResponse());

        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isOk());

        verify(contentService).getContents(isNull(), isNull(), isNull(), isNull(), isNull(), eq(1), eq(10)); // 기본 page 1, size 10
    }

    // ===== 기간 from·to (아카이빙) =====

    @Test
    void from_to_는_LocalDate_로_바뀌어_Service_에_전달() throws Exception {
        given(contentService.getContents(any(), any(), any(), any(), any(), anyInt(), anyInt())).willReturn(emptyResponse());

        mockMvc.perform(get(URL).param("from", "2026-11-01").param("to", "2026-11-30").with(user("1").roles("USER")))
                .andExpect(status().isOk());

        verify(contentService).getContents(isNull(), isNull(), isNull(),
                eq(LocalDate.of(2026, 11, 1)), eq(LocalDate.of(2026, 11, 30)), eq(1), eq(10));
    }

    @ParameterizedTest
    @ValueSource(strings = { "2026-13-01", "20261101", "abc" })
    void from_형식이_틀리면_400(String bad) throws Exception {
        mockMvc.perform(get(URL).param("from", bad).with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value("from"));
        verifyNoInteractions(contentService);
    }

    @Test
    void 서비스가_검증_실패를_던지면_400과_fieldErrors_가_그대로_나감() throws Exception {
        given(contentService.getContents(any(), any(), any(), any(), any(), anyInt(), anyInt()))
                .willThrow(new BusinessException(ErrorCode.COMMON_VALIDATION,
                        List.of(new ErrorResponse.FieldError("from", "시작일이 종료일보다 늦습니다."))));

        mockMvc.perform(get(URL).param("from", "2026-11-30").param("to", "2026-11-01").with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value("from"))
                .andExpect(jsonPath("$.error.fieldErrors[0].reason").value("시작일이 종료일보다 늦습니다."));
    }

    // ===== CONTENT-08 홈 달력 =====

    private static final String CALENDAR_URL = "/api/contents/calendar";

    @Test
    void 달력_토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(CALENDAR_URL).param("month", "2026-11"))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(contentService);
    }

    @Test
    void 달력_month_가_없으면_400() throws Exception {
        mockMvc.perform(get(CALENDAR_URL).with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value("month"));
        verifyNoInteractions(contentService);
    }

    @ParameterizedTest
    @ValueSource(strings = { "2026-13", "2026-1", "2026-11-01", "202611", "abc" })
    void 달력_month_형식이_틀리면_400(String badMonth) throws Exception {
        mockMvc.perform(get(CALENDAR_URL).param("month", badMonth).with(user("1").roles("USER")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value("month"));
        verifyNoInteractions(contentService);
    }

    @Test
    void 달력_month_가_맞으면_200_이고_JSON_키가_명세와_같음() throws Exception {
        Map<ContentType, Long> counts = Map.of(
                ContentType.NEWS, 3L, ContentType.LAW, 0L, ContentType.MOEL, 2L, ContentType.SIREN, 0L);
        given(contentService.getCalendar(YearMonth.of(2026, 11))).willReturn(new ContentCalendarResponse(
                "2026-11", 5, counts, List.of(new ContentCalendarResponse.Day(LocalDate.of(2026, 11, 1), 5, counts))));

        mockMvc.perform(get(CALENDAR_URL).param("month", "2026-11").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.month").value("2026-11"))
                .andExpect(jsonPath("$.data.total").value(5))
                .andExpect(jsonPath("$.data.totalByType.MOEL").value(2))
                .andExpect(jsonPath("$.data.days[0].date").value("2026-11-01"))
                .andExpect(jsonPath("$.data.days[0].total").value(5))
                .andExpect(jsonPath("$.data.days[0].countByType.SIREN").value(0));

        verify(contentService).getCalendar(YearMonth.of(2026, 11)); // "2026-11" → YearMonth 로 전달
    }

    /** 빈 응답 (4종 건수 0) */
    private static ContentListResponse emptyResponse() {
        return new ContentListResponse(
                new PageResponse<>(List.of(), 1, 10, 0, 0),
                Map.of(ContentType.NEWS, 0L, ContentType.LAW, 0L, ContentType.SIREN, 0L, ContentType.MOEL, 0L));
    }
}