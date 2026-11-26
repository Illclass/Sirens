package com.safesiren.backend.report.dto;

import java.util.List;

/** REPORT-01 정보 리포트 달력 응답 (로그인한 사람의 분야 리포트) */
public record ReportCalendarResponse(
        String month, // 조회한 달 "2026-11"
        String domainCode, // 내 담당 분야 (없으면 null → 프론트가 안내 표시)
        List<ReportDay> days // 리포트가 있는 날짜만, 날짜 오름차순 (없으면 [])
) {
}