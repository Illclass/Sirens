package com.safesiren.backend.notification.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.notification.dto.ReportMailRecipientResponse;
import com.safesiren.backend.notification.dto.ReportMailStatusFilter;
import com.safesiren.backend.notification.dto.ReportMailSummaryResponse;
import com.safesiren.backend.notification.service.AdminReportMailService;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import java.time.LocalDate;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 발송 현황 API (관리자 전용: SecurityConfig 에서 /api/admin/** 를 ADMIN 만 허용) */
@RestController
@RequestMapping("/admin/report-mails") // WebConfig 가 /api 를 붙여 → /api/admin/report-mails
@RequiredArgsConstructor
public class AdminReportMailController {

    private final AdminReportMailService adminReportMailService;

    /** ADMIN-01 발송 현황 요약: GET /api/admin/report-mails?date=2026-11-26 (date 없으면 최신 발송일) */
    @GetMapping
    public ResponseEntity<ApiResponse<ReportMailSummaryResponse>> getSummary(
            @RequestParam(required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) { // 형식이 틀리면 400
        return ResponseEntity.ok(ApiResponse.of(adminReportMailService.getSummary(date)));
    }

    /** ADMIN-02 리포트별 발송 내역: GET /api/admin/report-mails/101?status=FAILED&page=1&size=20 */
    @GetMapping("/{reportId}")
    public ResponseEntity<ApiResponse<PageResponse<ReportMailRecipientResponse>>> getRecipients(
            @PathVariable Long reportId,
            @RequestParam(defaultValue = "ALL") ReportMailStatusFilter status, // ALL/SENT/FAILED/PENDING, 그 외 400
            @RequestParam(defaultValue = "1") @Min(1) int page,
            @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        return ResponseEntity.ok(ApiResponse.of(adminReportMailService.getRecipients(reportId, status, page, size)));
    }

    /** ADMIN-03 리포트 본문: GET /api/admin/report-mails/101/report (MAIL-02 의 report 와 같은 모양) */
    @GetMapping("/{reportId}/report")
    public ResponseEntity<ApiResponse<ReportDetailResponse>> getReport(@PathVariable Long reportId) {
        return ResponseEntity.ok(ApiResponse.of(adminReportMailService.getReport(reportId)));
    }
}
