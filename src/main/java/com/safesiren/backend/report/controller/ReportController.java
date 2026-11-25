package com.safesiren.backend.report.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.report.dto.ReportCalendarResponse;
import com.safesiren.backend.report.service.ReportService;
import java.time.YearMonth;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import org.springframework.web.bind.annotation.PathVariable;

/** 정보 리포트 API */
@RestController
@RequestMapping("/reports") // WebConfig 가 /api 를 붙여 → /api/reports
@RequiredArgsConstructor
public class ReportController {

    private final ReportService reportService;

    /** REPORT-01 정보 리포트 달력: GET /api/reports?month=2026-11 (로그인한 사람의 분야 리포트) */
    @GetMapping
    public ResponseEntity<ApiResponse<ReportCalendarResponse>> getCalendar(
            @AuthenticationPrincipal Long userId, // 필터가 토큰에서 꺼내 넣어준 로그인 사용자 번호
            @RequestParam YearMonth month) { // 필수. 형식이 틀리면 400, 없으면 400
        return ResponseEntity.ok(ApiResponse.of(reportService.getCalendar(userId, month)));
    }

    /** REPORT-02 정보 리포트 상세: GET /api/reports/90002 */
    @GetMapping("/{reportId}")
    public ResponseEntity<ApiResponse<ReportDetailResponse>> getReport(@PathVariable Long reportId) {
        return ResponseEntity.ok(ApiResponse.of(reportService.getReport(reportId)));
    }
}