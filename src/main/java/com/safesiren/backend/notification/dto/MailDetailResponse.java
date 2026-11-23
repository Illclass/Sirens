package com.safesiren.backend.notification.dto;

import java.time.OffsetDateTime;
import java.util.List;

/** MAIL-02 받은 메일 상세 응답 */
public record MailDetailResponse(
        Long notificationId,
        Long dispatchId,
        String subject,
        String senderName,
        String senderEmail,
        OffsetDateTime receivedAt,
        String body,
        List<ContentItem> contents) {

    public record ContentItem(
            Long contentId,
            String contentType,
            String title,
            String summary) {
    }
}