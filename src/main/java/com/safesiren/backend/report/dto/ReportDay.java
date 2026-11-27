package com.safesiren.backend.report.dto;

import java.time.LocalDate;

/**
 * 달력 한 칸: 리포트가 있는 날짜 + 그날 리포트 번호
 * ReportRepository 의 select new 로 바로 채워짐 (생성자 인자 순서 = 쿼리 select 순서)
 */
public record ReportDay(
        LocalDate date, // report.report_date → JSON "2026-11-16"
        Long reportId // report.report_id → 날짜를 누르면 REPORT-02 에 넘길 번호
) {
}