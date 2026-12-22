package com.safesiren.backend.notification.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.notification.dto.ReportMailStatusFilter;
import com.safesiren.backend.notification.dto.ReportMailSummaryResponse;
import com.safesiren.backend.notification.service.AdminReportMailService;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import java.time.OffsetDateTime;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * 발송 현황 API 컨트롤러 테스트 (DB 없이 웹 계층만)
 * - 권한: 토큰 없음 401 / USER 403 / ADMIN 200
 * - 파라미터 검증: 잘못된 date·status·page·size → 400
 * - 리포트 없음 → 404
 */
@WebMvcTest(AdminReportMailController.class)
@Import(SecurityConfig.class) // 실제 보안 규칙(/api/admin/** = ADMIN)으로 검사
@ActiveProfiles("test") // application-test.yml 사용 (SERVER_PORT 등 환경변수 없이 실행)
class AdminReportMailControllerTest {

    private static final String URL = "/api/admin/report-mails";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AdminReportMailService adminReportMailService; // 서비스는 가짜로 대체

    @MockBean
    private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 해서 가짜로 등록

    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    // ===== 권한 =====

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(adminReportMailService);
    }

    @Test
    void 일반_사용자는_403() throws Exception {
        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("AUTH_FORBIDDEN"));
        verifyNoInteractions(adminReportMailService);
    }

    // ===== ADMIN-01 =====

    @Test
    void 관리자는_요약_조회_200() throws Exception {
        LocalDate date = LocalDate.of(2026, 11, 26);
        given(adminReportMailService.getSummary(date))
                .willReturn(new ReportMailSummaryResponse(date, List.of()));

        mockMvc.perform(get(URL).param("date", "2026-11-26").with(user("1").roles("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.date").value("2026-11-26"))
                .andExpect(jsonPath("$.data.reports").isArray());
    }

    @Test
    void date를_생략하면_null로_서비스_호출() throws Exception {
        given(adminReportMailService.getSummary(null))
                .willReturn(new ReportMailSummaryResponse(LocalDate.of(2026, 11, 26), List.of()));

        mockMvc.perform(get(URL).with(user("1").roles("ADMIN")))
                .andExpect(status().isOk());
        verify(adminReportMailService).getSummary(null);
    }

    @Test
    void date_형식이_틀리면_400() throws Exception {
        mockMvc.perform(get(URL).param("date", "2026-13-01").with(user("1").roles("ADMIN")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(adminReportMailService);
    }

    // ===== ADMIN-02 =====

    @Test
    void 관리자는_수신자_내역_조회_200() throws Exception {
        given(adminReportMailService.getRecipients(101L, ReportMailStatusFilter.FAILED, 1, 20))
                .willReturn(new PageResponse<>(List.of(), 1, 20, 0, 0));

        mockMvc.perform(get(URL + "/101")
                        .param("status", "FAILED").param("page", "1").param("size", "20")
                        .with(user("1").roles("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.page").value(1))
                .andExpect(jsonPath("$.data.items").isArray());
    }

    @Test
    void 없는_status_값이면_400() throws Exception {
        mockMvc.perform(get(URL + "/101").param("status", "FOO").with(user("1").roles("ADMIN")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(adminReportMailService);
    }

    @Test
    void page가_0이면_400() throws Exception {
        mockMvc.perform(get(URL + "/101").param("page", "0").with(user("1").roles("ADMIN")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(adminReportMailService);
    }

    @Test
    void size가_100을_넘으면_400() throws Exception {
        mockMvc.perform(get(URL + "/101").param("size", "101").with(user("1").roles("ADMIN")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
        verifyNoInteractions(adminReportMailService);
    }

    @Test
    void 리포트가_없으면_404() throws Exception {
        given(adminReportMailService.getRecipients(anyLong(), any(), anyInt(), anyInt()))
                .willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get(URL + "/999999").with(user("1").roles("ADMIN")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }
    
    // ===== 읽음 필드 JSON 키 =====

    @Test
    void 요약_응답에_lastReadAt_이_들어감() throws Exception {
        LocalDate date = LocalDate.of(2026, 11, 26);
        var summary = new ReportMailSummaryResponse.ReportMailSummary(102L, ReportType.CUSTOM, date, "M1", "경영·KPI",
                "제목", 1, 1, 0, 0, OffsetDateTime.parse("2026-11-26T08:21:12+09:00"),
                1, OffsetDateTime.parse("2026-11-26T09:12:30+09:00"));
        given(adminReportMailService.getSummary(date)).willReturn(new ReportMailSummaryResponse(date, List.of(summary)));

        mockMvc.perform(get(URL).param("date", "2026-11-26").with(user("1").roles("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.reports[0].lastReadAt").value("2026-11-26T09:12:30+09:00"))
                .andExpect(jsonPath("$.data.reports[0].readCount").value(1));
    }

    // ===== ADMIN-03 =====

    @Test
    void 관리자는_리포트_본문_조회_200() throws Exception {
        given(adminReportMailService.getReport(102L)).willReturn(new ReportDetailResponse(102L, ReportType.CUSTOM,
                LocalDate.of(2026, 11, 26), new ReportDetailResponse.Domain("M1", "경영·KPI"),
                "제목", "요약", List.of(), null, null, null));

        mockMvc.perform(get(URL + "/102/report").with(user("1").roles("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.reportId").value(102))
                .andExpect(jsonPath("$.data.domain.code").value("M1"));
    }

    @Test
    void 일반_사용자는_리포트_본문_403() throws Exception {
        mockMvc.perform(get(URL + "/102/report").with(user("1").roles("USER")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("AUTH_FORBIDDEN"));
        verifyNoInteractions(adminReportMailService);
    }

    @Test
    void 없는_리포트_본문은_404() throws Exception {
        given(adminReportMailService.getReport(999999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get(URL + "/999999/report").with(user("1").roles("ADMIN")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }
}
