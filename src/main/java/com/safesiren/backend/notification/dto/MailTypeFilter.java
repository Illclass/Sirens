package com.safesiren.backend.notification.dto;

/**
 * MAIL-01 type 파라미터
 * - 이 3개 외의 값이 오면 Spring 이 변환에 실패 → 400 + fieldErrors[type]
 * - ALL 은 "필터 없음"이라 쿼리에는 null 을 넘김
 */
public enum MailTypeFilter {

    ALL(null),
    DAILY("DAILY"),
    CUSTOM("CUSTOM");

    private final String reportType; // 쿼리의 :type 에 넘길 값

    MailTypeFilter(String reportType) {
        this.reportType = reportType;
    }

    public String reportType() {
        return reportType;
    }
}