package com.safesiren.backend.notification.dto;

import com.safesiren.backend.report.dto.ReportDetailResponse;
import java.time.OffsetDateTime;

/** MAIL-02 받은 소식 상세 응답 */
public record MailDetailResponse(
        Long notificationId,
        OffsetDateTime receivedAt, // 발송 성공 시각 (KST)
        boolean isRead, // 이 호출로 읽음 처리되므로 항상 true
        ReportDetailResponse report) { // 리포트 본문
}