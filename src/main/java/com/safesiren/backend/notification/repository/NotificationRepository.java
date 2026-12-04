package com.safesiren.backend.notification.repository;

import com.safesiren.backend.notification.entity.Notification;
import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import com.safesiren.backend.notification.batch.ReportMailTarget;
import java.time.LocalDate;

public interface NotificationRepository extends JpaRepository<Notification, Long> {

    /** 받은 소식 공통 조건: 내 메일 + 리포트 메일 + 발송 성공 + 숨기지 않음 */
    String INBOX_WHERE = """
            where n.user_id = :userId
              and n.notification_type = 'REPORT'
              and n.email_status = 'SENT'
              and n.hidden_at is null
            """;

    /** MAIL-01 필터: type(null 이면 전체), unreadOnly(true 면 안 읽은 것만) */
    String INBOX_FILTER = """
              and (cast(:type as text) is null or r.report_type = cast(:type as text))
              and (:unreadOnly = false or n.read_at is null)
            """;

    /**
     * MAIL-01: 받은 소식 목록
     * 정렬: 리포트 날짜 최신 → 같은 날 DAILY 먼저 → 발송 최신 → 번호 큰 순
     * ⚠ 정렬은 쿼리에 고정 (case 식이라 Sort 로 표현 불가). Pageable 은 정렬 없이 PageRequest.of(page, size) 로 넘길 것.
     *   Sort 를 넣으면 order by 끝에 덧붙어, 필드명이면 SQL 오류(500), 컬럼명이면 notification_id 뒤라 효과 없음
     */
    @Query(value = """
            select n.notification_id       as "notificationId",
                   r.report_id             as "reportId",
                   r.report_type           as "reportType",
                   r.report_date           as "reportDate",
                   r.domain_code           as "domainCode",
                   wd.name                 as "domainName",
                   r.title                 as "subject",
                   n.emailed_at            as "receivedAt",
                   (n.read_at is not null) as "isRead"
            from notification n
            join report r on r.report_id = n.report_id
            left join work_domain wd on wd.domain_code = r.domain_code
            """ + INBOX_WHERE + INBOX_FILTER + """
            order by r.report_date desc,
                     case when r.report_type = 'DAILY' then 0 else 1 end,
                     n.emailed_at desc,
                     n.notification_id desc
            """, countQuery = """
            select count(*)
            from notification n
            join report r on r.report_id = n.report_id
            """ + INBOX_WHERE + INBOX_FILTER, nativeQuery = true)
    Page<InboxMailRow> findInboxReportMails(
            @Param("userId") Long userId,
            @Param("type") String type,
            @Param("unreadOnly") boolean unreadOnly,
            Pageable pageable);

    /** MAIL-01: 안 읽은 수 + 종류별 건수 (필터와 상관없이 전체 기준) */
    @Query(value = """
            select count(*) filter (where n.read_at is null)        as "unreadCount",
                   count(*) filter (where r.report_type = 'DAILY')  as "dailyCount",
                   count(*) filter (where r.report_type = 'CUSTOM') as "customCount"
            from notification n
            join report r on r.report_id = n.report_id
            """ + INBOX_WHERE, nativeQuery = true)
    InboxCountRow countInbox(@Param("userId") Long userId);

    /** MAIL-02: 내 메일 1건 (읽음 처리용 엔티티) */
    Optional<Notification> findByIdAndUserIdAndNotificationTypeAndEmailStatusAndHiddenAtIsNull(
            Long id, Long userId, String notificationType, String emailStatus);

    /**
     * 배치 A: 그날 리포트마다 받는 사람별 메일 기록(PENDING) 생성
     * - DAILY  → 활성 사용자 전원 (기획담당자 포함)
     * - CUSTOM → 그 분야 활성 일반 사용자(USER)만. 기획담당자(ADMIN)는 담당 분야가 있어도 받지 않음
     *   (기획담당자는 발송 현황 ADMIN-03 으로 모든 분야 리포트를 봄. 받으면 분야 담당자의 열람 집계에 섞임)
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
                     and (r.report_type = 'DAILY'
                          or (u.role = 'USER' and u.domain_code = r.domain_code))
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

    /**
     * 배치 B ⑤: 보내기 직전 한 통씩 다시 확인하고 잠금 시각을 지금으로 갱신
     * - 아직 SENDING 이고, 시도 횟수가 이 배치가 잡았을 때와 같고, 받는 사람이 ACTIVE·미탈퇴일 때만 1
     * - 시도 횟수 비교: 다른 서버가 ①로 복구(시도 횟수 +1)한 뒤 ③으로 다시 SENDING 으로 잡았으면
     *   상태는 같은 SENDING 이어도 횟수가 달라서 이 배치는 건너뜀 → 두 서버가 같은 메일을 보내지 않음
     * - 잠금 시각을 갱신하므로, 배치가 오래 걸려도 이 메일은 ①의 "멈춘 메일"로 복구되지 않음
     * @return 1 이면 보내도 됨, 0 이면 보내지 않음
     */
    @Modifying
    @Query(
            value = """
                    update notification n
                    set email_locked_at = now()
                    where n.notification_id = :id
                      and n.email_status = 'SENDING'
                      and n.email_attempt_count = :attemptCount
                      and exists (select 1 from users u
                                  where u.user_id = n.user_id
                                    and u.status = 'ACTIVE'
                                    and u.deleted_at is null)
                    """,
            nativeQuery = true)
    int claimForSend(@Param("id") Long id, @Param("attemptCount") int attemptCount);

    /**
     * 배치 B ⑤-1: 받는 사람이 그사이 정지·탈퇴했으면 보내지 않고 NONE 으로 바꿈
     * (NONE 은 발송 현황 ADMIN-03 집계에서 빠지므로 "실패"로 잡히지 않음)
     * (시도 횟수 조건: 다른 서버가 다시 잡은 메일은 건드리지 않음 — 그 서버가 알아서 처리)
     * @return 1 이면 정지·탈퇴로 건너뜀, 0 이면 다른 서버가 복구해 간 메일
     */
    @Modifying
    @Query(
            value = """
                    update notification n
                    set email_status = 'NONE',
                        email_locked_at = null,
                        email_next_retry_at = null,
                        email_last_error = '받는 사람이 정지·탈퇴해서 보내지 않음'
                    where n.notification_id = :id
                      and n.email_status = 'SENDING'
                      and n.email_attempt_count = :attemptCount
                      and not exists (select 1 from users u
                                      where u.user_id = n.user_id
                                        and u.status = 'ACTIVE'
                                        and u.deleted_at is null)
                    """,
            nativeQuery = true)
    int skipInactiveRecipient(@Param("id") Long id, @Param("attemptCount") int attemptCount);

    /**
     * 배치 B ⑥: 발송 결과 기록용 조회 — 행을 잠가서 읽음 (SELECT … FOR UPDATE)
     * 기록 트랜잭션이 끝날 때까지 다른 서버의 복구·기록이 이 행을 바꾸지 못하고 기다리므로,
     * "아직 이 배치가 잡은 그대로인지" 확인한 뒤 저장하기까지 사이에 끼어들 수 없다.
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select n from Notification n where n.id = :id")
    Optional<Notification> findByIdForUpdate(@Param("id") Long id);

    /** 배치 B ④: 발송에 필요한 정보 (받는 사람 이메일 + 리포트 내용 + 분야 이름) */
    @Query("""
            select new com.safesiren.backend.notification.batch.ReportMailTarget(
                n.id, u.email, r.id, r.reportType, r.reportDate, r.domainCode, wd.name, r.title, r.summary, r.pdfKey,
                n.emailAttemptCount)
            from Notification n
            join User u on u.id = n.userId
            join Report r on r.id = n.reportId
            left join WorkDomain wd on wd.code = r.domainCode
            where n.id in :ids
            order by n.id
            """)
    List<ReportMailTarget> findReportMailTargets(@Param("ids") Collection<Long> ids);

    /**
     * ADMIN-01: 날짜를 안 주면 쓸 "최신 발송일"
     * = 리포트 메일(notification)이 1통이라도 만들어진 가장 최근 리포트 날짜. 없으면 null
     */
    @Query("""
            select max(r.reportDate)
            from Report r
            where exists (
                select 1 from Notification n
                where n.reportId = r.id
                  and n.notificationType = 'REPORT'
                  and n.emailStatus <> 'NONE'
                  )
            """)
    LocalDate findLatestReportMailDate();

    /**
     * ADMIN-01: 그날 리포트별 메일 상태 집계 (리포트 1건 = 1줄, 실제로 있는 리포트만)
     * - 성공 = SENT / 실패 = FAILED + UNKNOWN / 진행 중 = PENDING + SENDING + RETRY
     * - 메일이 아직 없는 리포트도 0건으로 나오도록 report 기준 LEFT JOIN
     * - 정렬: DAILY 먼저, 그다음 CUSTOM 분야 코드 순
     * - 별칭은 큰따옴표로 감싸야 대소문자가 유지되어 getter 와 연결됨
     * - 열람(readCount·lastReadAt)은 발송 성공(SENT) 메일만: 화면이 readCount / sentCount 로 보여 주므로 항상 readCount <= sentCount
     */
    @Query(value = """
            select r.report_id   as "reportId",
                   r.report_type as "reportType",
                   r.domain_code as "domainCode",
                   wd.name       as "domainName",
                   r.title       as "title",
                   count(n.notification_id)                                                  as "totalCount",
                   count(*) filter (where n.email_status = 'SENT')                           as "sentCount",
                   count(*) filter (where n.email_status in ('FAILED', 'UNKNOWN'))           as "failedCount",
                   count(*) filter (where n.email_status in ('PENDING', 'SENDING', 'RETRY')) as "pendingCount",
                   max(n.emailed_at) as "lastSentAt",
                   count(*) filter (where n.email_status = 'SENT' and n.read_at is not null) as "readCount",
                   max(n.read_at) filter (where n.email_status = 'SENT')                    as "lastReadAt"
            from report r
            left join work_domain wd on wd.domain_code = r.domain_code
            left join notification n
              on n.report_id = r.report_id
             and n.notification_type = 'REPORT'
             and n.email_status <> 'NONE'
            where r.report_date = :reportDate
            group by r.report_id, r.report_type, r.domain_code, wd.name, r.title
            order by case when r.report_type = 'DAILY' then 0 else 1 end, r.domain_code
            """, nativeQuery = true)
    List<ReportMailSummaryRow> findReportMailSummaries(@Param("reportDate") LocalDate reportDate);

    /**
     * ADMIN-02: 리포트 1건의 수신자별 발송 내역 (상태 필터 + 페이지)
     * - statuses: 서비스가 ALL/SENT/FAILED/PENDING 을 실제 DB 상태 목록으로 바꿔서 넘김
     * - 정렬: 실패 → 진행 중 → 성공, 같은 상태끼리는 이름 순
     */
    @Query(value = """
            select n.notification_id     as "notificationId",
                   u.user_id             as "userId",
                   u.name                as "userName",
                   u.email               as "userEmail",
                   u.domain_code         as "domainCode",
                   n.email_status        as "emailStatus",
                   n.email_last_error    as "emailLastError",
                   n.email_attempt_count as "emailAttemptCount",
                   n.emailed_at          as "emailedAt",
                   n.read_at             as "readAt"
            from notification n
            join users u on u.user_id = n.user_id
            where n.report_id = :reportId
              and n.notification_type = 'REPORT'
              and n.email_status in (:statuses)
            order by case
                       when n.email_status in ('FAILED', 'UNKNOWN') then 0
                       when n.email_status in ('PENDING', 'SENDING', 'RETRY') then 1
                       else 2
                     end,
                     u.name, n.notification_id
            """, countQuery = """
            select count(*)
            from notification n
            where n.report_id = :reportId
              and n.notification_type = 'REPORT'
              and n.email_status in (:statuses)
            """, nativeQuery = true)
    Page<ReportMailRecipientRow> findReportMailRecipients(
            @Param("reportId") Long reportId,
            @Param("statuses") Collection<String> statuses,
            Pageable pageable);

    /** MAIL-01 목록 한 줄 (getter 이름 = 쿼리 별칭) */
    interface InboxMailRow {
        Long getNotificationId();

        Long getReportId();

        String getReportType(); // "DAILY" / "CUSTOM"

        LocalDate getReportDate();

        String getDomainCode(); // DAILY 면 null

        String getDomainName(); // DAILY 면 null

        String getSubject();

        Instant getReceivedAt();

        Boolean getIsRead();
    }

    /** MAIL-01 건수 */
    interface InboxCountRow {
        Long getUnreadCount();

        Long getDailyCount();

        Long getCustomCount();
    }

    /** ADMIN-01 리포트별 집계 한 줄 (getter 이름 = 쿼리 별칭) */
    interface ReportMailSummaryRow {
        Long getReportId();

        String getReportType(); // "DAILY" / "CUSTOM"

        String getDomainCode(); // DAILY 면 null

        String getDomainName(); // DAILY 면 null

        String getTitle();

        Long getTotalCount();

        Long getSentCount();

        Long getFailedCount();

        Long getPendingCount();

        Instant getLastSentAt(); // 성공한 메일이 없으면 null

        Long getReadCount(); // 읽은 사람 수 (받은 소식에서 처음 연 사람)

        Instant getLastReadAt(); // 가장 늦게 읽은 시각, 아무도 안 읽었으면 null
    }

    /** ADMIN-02 수신자별 발송 내역 한 줄 */
    interface ReportMailRecipientRow {
        Long getNotificationId();

        Long getUserId();

        String getUserName();

        String getUserEmail();

        String getDomainCode();

        String getEmailStatus();

        String getEmailLastError();

        Integer getEmailAttemptCount();

        Instant getEmailedAt();
        
        Instant getReadAt(); // 읽은 시각, 안 읽었으면 null
    }
}
