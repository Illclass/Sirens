package com.safesiren.backend.notification.dto;

import java.time.OffsetDateTime;
import java.util.List;

/** MAIL-01 받은 메일 목록 응답 */
public record MailListResponse(
        List<Item> items,
        int page,
        int size,
        long totalElements,
        int totalPages) {

    public record Item(
            Long notificationId,
            Long dispatchId,
            String contentType,
            String subject,
            OffsetDateTime receivedAt,
            boolean isRead) {
    }
}