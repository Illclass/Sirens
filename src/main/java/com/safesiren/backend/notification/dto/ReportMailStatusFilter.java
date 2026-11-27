package com.safesiren.backend.notification.dto;

import java.util.List;

/**
 * ADMIN-02 status 파라미터: 화면의 상태 묶음 → 실제 DB email_status 목록
 * (ADMIN-01 의 sentCount / failedCount / pendingCount 와 같은 기준)
 */
public enum ReportMailStatusFilter {

    ALL(List.of("SENT", "FAILED", "UNKNOWN", "PENDING", "SENDING", "RETRY")),
    SENT(List.of("SENT")), // 성공
    FAILED(List.of("FAILED", "UNKNOWN")), // 실패 (최종 실패 + 결과 모름)
    PENDING(List.of("PENDING", "SENDING", "RETRY")); // 진행·재시도 중

    private final List<String> statuses;

    ReportMailStatusFilter(List<String> statuses) {
        this.statuses = statuses;
    }

    public List<String> statuses() {
        return statuses;
    }
}
