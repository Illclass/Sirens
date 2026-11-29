package com.safesiren.backend.notification.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

/** MAIL-01 받은 소식 목록 응답 */
public record MailListResponse(
        List<Item> items,
        int page,
        int size,
        long totalElements,
        int totalPages,
        long unreadCount, // 안 읽은 수 (필터와 상관없이 전체)
        CountByType countByType) { // 칩 옆 건수 (필터와 상관없이 전체)

    public record Item(
            Long notificationId,
            Long reportId,
            String reportType, // DAILY / CUSTOM
            LocalDate reportDate,
            ReportDetailResponse.Domain domain, // DAILY 면 null
            String subject, // report.title
            OffsetDateTime receivedAt, // 발송 성공 시각 (KST)
            boolean isRead) {
    }

    /** { "DAILY": 3, "CUSTOM": 2 } (JSON 키를 대문자로) */
    public record CountByType(
            @JsonProperty("DAILY") long daily,
            @JsonProperty("CUSTOM") long custom) {
    }
}