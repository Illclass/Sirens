package com.safesiren.backend.notification.repository;

import com.safesiren.backend.notification.entity.Notification;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface NotificationRepository extends JpaRepository<Notification, Long> {

    /** MAIL-01: 받은 메일 목록 조회 (발송 완료 + 미숨김 DISPATCH, emailed_at 최신순) */
    @Query(
            value = """
                    SELECT
                        n.notification_id AS notificationId,
                        n.dispatch_id     AS dispatchId,
                        (
                            SELECT c.content_type
                            FROM dispatch_item di
                            JOIN content c ON c.content_id = di.content_id
                            WHERE di.dispatch_id = n.dispatch_id
                            ORDER BY di.sort_order ASC, di.content_id ASC
                            LIMIT 1
                        )                 AS contentType,
                        d.title           AS subject,
                        n.emailed_at      AS receivedAt,
                        (n.read_at IS NOT NULL) AS isRead
                    FROM notification n
                    JOIN dispatch d ON d.dispatch_id = n.dispatch_id
                    WHERE n.user_id = :userId
                      AND n.notification_type = 'DISPATCH'
                      AND n.email_status = 'SENT'
                      AND n.hidden_at IS NULL
                    ORDER BY n.emailed_at DESC, n.notification_id DESC
                    """,
            countQuery = """
                    SELECT COUNT(*)
                    FROM notification n
                    WHERE n.user_id = :userId
                      AND n.notification_type = 'DISPATCH'
                      AND n.email_status = 'SENT'
                      AND n.hidden_at IS NULL
                    """,
            nativeQuery = true)
    Page<MailListProjection> findInboxMails(@Param("userId") Long userId, Pageable pageable);

    /** MAIL-02: 받은 메일 상세 조회 (본인 소유 + DISPATCH + 미숨김) */
    @Query(
            value = """
                    SELECT
                        n.notification_id AS notificationId,
                        n.dispatch_id     AS dispatchId,
                        d.title           AS subject,
                        u.name            AS senderName,
                        u.email           AS senderEmail,
                        n.emailed_at      AS receivedAt,
                        d.message         AS body
                    FROM notification n
                    JOIN dispatch d ON d.dispatch_id = n.dispatch_id
                    LEFT JOIN users u ON u.user_id = d.sender_id
                    WHERE n.notification_id = :notificationId
                      AND n.user_id = :userId
                      AND n.notification_type = 'DISPATCH'
                      AND n.hidden_at IS NULL
                    """,
            nativeQuery = true)
    Optional<MailDetailProjection> findInboxMailDetail(
            @Param("notificationId") Long notificationId,
            @Param("userId") Long userId);

    /** MAIL-02: 메일에 담긴 소식 목록 (sort_order 오름차순) */
    @Query(
            value = """
                    SELECT
                        c.content_id   AS contentId,
                        c.content_type AS contentType,
                        c.title        AS title,
                        c.preview      AS summary
                    FROM dispatch_item di
                    JOIN content c ON c.content_id = di.content_id
                    WHERE di.dispatch_id = :dispatchId
                    ORDER BY di.sort_order ASC, di.content_id ASC
                    """,
            nativeQuery = true)
    List<MailContentProjection> findDispatchContents(@Param("dispatchId") Long dispatchId);

    /** MAIL-02 읽음 갱신 및 MAIL-03 일괄 처리용 엔티티 조회 */
    List<Notification> findAllByIdInAndUserIdAndNotificationTypeAndHiddenAtIsNull(
            Collection<Long> ids,
            Long userId,
            String notificationType);

    Optional<Notification> findByIdAndUserIdAndNotificationTypeAndHiddenAtIsNull(
            Long id,
            Long userId,
            String notificationType);

    interface MailListProjection {
        Long getNotificationId();
        Long getDispatchId();
        String getContentType();
        String getSubject();
        Instant getReceivedAt();
        Boolean getIsRead();
    }

    interface MailDetailProjection {
        Long getNotificationId();
        Long getDispatchId();
        String getSubject();
        String getSenderName();
        String getSenderEmail();
        Instant getReceivedAt();
        String getBody();
    }

    interface MailContentProjection {
        Long getContentId();
        String getContentType();
        String getTitle();
        String getSummary();
    }
}