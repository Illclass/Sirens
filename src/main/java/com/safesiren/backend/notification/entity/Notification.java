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
}