package com.safesiren.backend.notification.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

/** 수신자별 받은 메일함 · 알림함 (notification 테이블) */
@Entity
@Table(name = "notification")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EntityListeners(AuditingEntityListener.class)
public class Notification {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "notification_id")
    private Long id;

    @Column(name = "user_id", nullable = false)
    private Long userId;

    @Column(name = "notification_type", nullable = false, length = 50)
    private String notificationType;

    @Column(name = "content_id")
    private Long contentId;

    @Column(name = "dispatch_id")
    private Long dispatchId;

    @Column(name = "report_id")
    private Long reportId;

    @Column(name = "read_at")
    private OffsetDateTime readAt;

    @Column(name = "email_status", nullable = false, length = 20)
    private String emailStatus;

    @Column(name = "provider_message_id")
    private String providerMessageId;

    @Column(name = "email_attempt_count", nullable = false)
    private Integer emailAttemptCount = 0;

    @Column(name = "email_locked_at")
    private OffsetDateTime emailLockedAt;

    @Column(name = "email_next_retry_at")
    private OffsetDateTime emailNextRetryAt;

    @Column(name = "email_last_error")
    private String emailLastError;

    @Column(name = "emailed_at")
    private OffsetDateTime emailedAt;

    @CreatedDate
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Column(name = "hidden_at")
    private OffsetDateTime hiddenAt;

    /** 읽음 처리 (이미 읽은 건 기존 시각 유지) */
    public void markRead(OffsetDateTime now) {
        if (this.readAt == null) {
            this.readAt = now;
        }
    }

    /** 안 읽음 처리 */
    public void markUnread() {
        this.readAt = null;
    }

    /** 삭제(숨김) 처리 (이미 숨긴 건 기존 시각 유지) */
    public void hide(OffsetDateTime now) {
        if (this.hiddenAt == null) {
            this.hiddenAt = now;
        }
    }

    /** 발송 성공 → SENT (잠금 해제, 발송 시각 기록) */
    public void markSent(String messageId, OffsetDateTime sentAt) {
        this.emailStatus = "SENT";
        this.providerMessageId = messageId;
        this.emailedAt = sentAt; // DB 제약: SENT 이면 emailed_at 필수
        this.emailAttemptCount = this.emailAttemptCount + 1;
        this.emailLockedAt = null; // DB 제약: SENDING 이 아니면 잠금 시각 없음
        this.emailNextRetryAt = null;
        this.emailLastError = null;
    }

    /** 일시적 실패 → RETRY (nextRetryAt 이 지나면 배치 B 가 다시 보냄) */
    public void markRetry(String error, OffsetDateTime nextRetryAt) {
        this.emailStatus = "RETRY";
        this.emailAttemptCount = this.emailAttemptCount + 1;
        this.emailLockedAt = null;
        this.emailNextRetryAt = nextRetryAt;
        this.emailLastError = error;
    }

    /** 최종 실패 → FAILED (주소 오류, 최대 시도 초과) */
    public void markFailed(String error) {
        this.emailStatus = "FAILED";
        this.emailAttemptCount = this.emailAttemptCount + 1;
        this.emailLockedAt = null;
        this.emailNextRetryAt = null;
        this.emailLastError = error;
    }

}