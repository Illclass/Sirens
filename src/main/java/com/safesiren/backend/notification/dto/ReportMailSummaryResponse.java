package com.safesiren.backend.notification.dto;

import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

/**
 * ADMIN-01 발송 현황 요약 응답
 * - 그날 실제로 있는 리포트(DAILY + CUSTOM)마다 집계 숫자만 (수신자별 내역은 ADMIN-02)
 */
public record ReportMailSummaryResponse(
        LocalDate date, // 조회한 리포트 날짜 (생략했으면 서버가 고른 최신 발송일)
        List<ReportMailSummary> reports) {

    /** 리포트 1건의 발송 집계 */
    public record ReportMailSummary(
            Long reportId, // ADMIN-02 호출에 사용
            ReportType reportType, // DAILY / CUSTOM
            LocalDate reportDate,
            String domainCode, // DAILY 면 null
            String domainName, // DAILY 면 null
            String title,
            long totalCount, // 받는 사람 수 (= 성공 + 실패 + 진행 중)
            long sentCount, // 성공: SENT
            long failedCount, // 실패: FAILED + UNKNOWN
            long pendingCount, // 진행·재시도 중: PENDING + SENDING + RETRY
            OffsetDateTime lastSentAt, // 가장 늦게 성공한 발송 시각, 없으면 null
            long readCount, // 읽은 사람 수 (받은 소식에서 처음 연 사람). 화면은 readCount / sentCount
            OffsetDateTime lastReadAt) { // 가장 늦게 읽은 시각, 아무도 안 읽었으면 null
    }
}
