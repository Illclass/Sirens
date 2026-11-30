package com.safesiren.backend.notification.dto;

import java.time.OffsetDateTime;

/** ADMIN-02 수신자별 발송 내역 1줄 (PageResponse 의 items) */
public record ReportMailRecipientResponse(
        Long notificationId,
        Long userId,
        String userName,
        String userEmail,
        String domainCode, // 받는 사람의 담당 분야, 없으면 null
        String emailStatus, // SENT / FAILED / UNKNOWN / PENDING / SENDING / RETRY (DB 값 그대로)
        String emailLastError, // 최근 실패 사유, 성공했으면 null
        int emailAttemptCount, // 발송 시도 횟수
        OffsetDateTime emailedAt, // 발송 성공 시각, 성공 전이면 null
        OffsetDateTime readAt) { // 받은 소식에서 처음 연 시각, 안 읽었으면 null
}
