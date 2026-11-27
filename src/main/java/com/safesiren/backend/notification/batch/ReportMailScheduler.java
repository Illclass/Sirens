package com.safesiren.backend.notification.batch;

import com.safesiren.backend.notification.repository.NotificationRepository;
import java.time.LocalDate;
import java.time.ZoneId;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.javacrumbs.shedlock.spring.annotation.SchedulerLock;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/**
 * 배치 A: 리포트 메일 만들기 (하루 한 번)
 * 그날 리포트(DAILY + CUSTOM) → 받는 사람마다 notification(PENDING) 생성
 * 실제 발송은 배치 B(MailSendScheduler) 가 함
 */
@Slf4j
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "mail-batch", name = "enabled", havingValue = "true") // 켜져 있을 때만 동작
public class ReportMailScheduler {

    private final NotificationRepository notificationRepository;
    private final MailBatchProperties properties;

    @Scheduled(cron = "${mail-batch.report-cron}", zone = "${mail-batch.zone}")
    // 한 파드만 실행. 최소 1분은 락을 유지해서 두 파드 시계가 조금 어긋나도 두 번 실행되지 않게
    @SchedulerLock(name = "reportMailCreate", lockAtMostFor = "PT10M", lockAtLeastFor = "PT1M")
    @Transactional
    public void createReportMails() {
        LocalDate today = LocalDate.now(ZoneId.of(properties.zone()));
        int created = notificationRepository.insertReportMails(today);
        // 그날 리포트가 없으면 0건 (명세: 리포트가 없으면 그 메일은 보내지 않음)
        log.info("[MAIL_BATCH] {} 리포트 메일 {}건 생성", today, created);
    }
}