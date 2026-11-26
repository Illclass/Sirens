package com.safesiren.backend.notification.repository;

import com.safesiren.backend.notification.entity.Notification;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import com.safesiren.backend.notification.batch.ReportMailTarget;
import java.time.LocalDate;

public interface NotificationRepository extends JpaRepository<Notification, Long> {

    /** MAIL-01: 받은 메일 목록 조회 (발송 완료 + 미숨김 DISPATCH, emailed_at 최신순) */
    @Query(value = """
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
            """, countQuery = """
            SELECT COUNT(*)
            FROM notification n
            WHERE n.user_id = :userId
              AND n.notification_type = 'DISPATCH'
              AND n.email_status = 'SENT'
              AND n.hidden_at IS NULL
            """, nativeQuery = true)
    Page<MailListProjection> findInboxMails(@Param("userId") Long userId, Pageable pageable);

    /** MAIL-02: 받은 메일 상세 조회 (본인 소유 + DISPATCH + 미숨김) */
    @Query(value = """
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
            """, nativeQuery = true)
    Optional<MailDetailProjection> findInboxMailDetail(
            @Param("notificationId") Long notificationId,
            @Param("userId") Long userId);

    /** MAIL-02: 메일에 담긴 소식 목록 (sort_order 오름차순) */
    @Query(value = """
            SELECT
                c.content_id   AS contentId,
                c.content_type AS contentType,
                c.title        AS title,
                c.preview      AS summary
            FROM dispatch_item di
            JOIN content c ON c.content_id = di.content_id
            WHERE di.dispatch_id = :dispatchId
            ORDER BY di.sort_order ASC, di.content_id ASC
         """, nativeQuery = true)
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

    /**
     * 배치 A: 그날 리포트마다 받는 사람별 메일 기록(PENDING) 생성
     * - DAILY  → 활성 사용자 전원 / CUSTOM → 그 분야 활성 사용자
     * - (user_id, report_id) 가 이미 있으면 건너뜀 → 여러 번 실행해도 메일이 중복으로 안 생김
     * - uq_notification_user_report 가 부분 유니크 인덱스라 on conflict 에도 같은 where 조건을 적음
     * @return 새로 만든 기록 수
     */
    @Modifying
    @Query(
            value = """
                    insert into notification (user_id, notification_type, report_id, email_status)
                    select u.user_id, 'REPORT', r.report_id, 'PENDING'
                    from report r
                    join users u
                      on u.status = 'ACTIVE'
                     and u.deleted_at is null
                     and (r.report_type = 'DAILY' or u.domain_code = r.domain_code)
                    where r.report_date = :reportDate
                    on conflict (user_id, report_id) where report_id is not null do nothing
                    """,
            nativeQuery = true)
    int insertReportMails(@Param("reportDate") LocalDate reportDate);

    /**
     * 배치 B ①: SENDING 으로 오래 멈춘 메일 복구 (보내다가 서버가 꺼진 경우)
     * - 아직 시도 횟수가 남았으면 RETRY (바로 다시 보냄, 같은 메일이 두 번 갈 수 있음)
     * - 최대 횟수에 닿았으면 UNKNOWN (보냈는지 모름 → 포기)
     * SET 의 email_attempt_count 는 모두 "바꾸기 전 값" 기준으로 계산됨 (PostgreSQL)
     */
    @Modifying
    @Query(
            value = """
                    update notification
                    set email_status = case when email_attempt_count + 1 >= :maxAttempts then 'UNKNOWN' else 'RETRY' end,
                        email_next_retry_at = case when email_attempt_count + 1 >= :maxAttempts then null else now() end,
                        email_attempt_count = email_attempt_count + 1,
                        email_locked_at = null,
                        email_last_error = '발송 중 서버가 중단되어 결과를 알 수 없음'
                    where notification_type = 'REPORT'
                      and email_status = 'SENDING'
                      and email_locked_at < now() - make_interval(mins => :timeoutMinutes)
                    """,
            nativeQuery = true)
    int recoverStuckSending(
            @Param("timeoutMinutes") int timeoutMinutes,
            @Param("maxAttempts") int maxAttempts);

    /**
     * 배치 B ②: 지금 보낼 수 있는 리포트 메일 번호 (트랜잭션 안에서 호출, 행을 잠금)
     * - PENDING/RETRY 이고 재시도 시각이 지났음
     * - PDF 가 있거나, 없어도 기록 생성 후 pdfWaitMinutes 가 지났음 (= PDF 기다리기)
     * - SKIP LOCKED: 다른 트랜잭션이 잠근 행은 건너뜀 (락이 겹쳐도 중복 발송 방지)
     */
    @Query(
            value = """
                    select n.notification_id
                    from notification n
                    join report r on r.report_id = n.report_id
                    where n.notification_type = 'REPORT'
                      and n.email_status in ('PENDING', 'RETRY')
                      and (n.email_next_retry_at is null or n.email_next_retry_at <= now())
                      and (r.pdf_key is not null
                           or n.created_at <= now() - make_interval(mins => :pdfWaitMinutes))
                    order by n.notification_id
                    limit :limit
                    for update of n skip locked
                    """,
            nativeQuery = true)
    List<Long> findSendableIdsForUpdate(
            @Param("pdfWaitMinutes") int pdfWaitMinutes,
            @Param("limit") int limit);

    /** 배치 B ③: 가져온 메일을 SENDING 으로 표시 (②와 같은 트랜잭션에서) */
    @Modifying
    @Query(
            value = """
                    update notification
                    set email_status = 'SENDING', email_locked_at = now()
                    where notification_id in (:ids)
                    """,
            nativeQuery = true)
    int markSending(@Param("ids") Collection<Long> ids);

    /** 배치 B ④: 발송에 필요한 정보 (받는 사람 이메일 + 리포트 내용 + 분야 이름) */
    @Query("""
            select new com.safesiren.backend.notification.batch.ReportMailTarget(
                n.id, u.email, r.id, r.reportType, r.reportDate, r.domainCode, wd.name, r.title, r.summary, r.pdfKey)
            from Notification n
            join User u on u.id = n.userId
            join Report r on r.id = n.reportId
            left join WorkDomain wd on wd.code = r.domainCode
            where n.id in :ids
            order by n.id
            """)
    List<ReportMailTarget> findReportMailTargets(@Param("ids") Collection<Long> ids);
    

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