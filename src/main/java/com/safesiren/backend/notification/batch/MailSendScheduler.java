package com.safesiren.backend.notification.batch;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.javacrumbs.shedlock.spring.annotation.SchedulerLock;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * 배치 B: 메일 보내기 (1분마다 확인, 보낼 게 없으면 바로 끝)
 * PDF 를 기다리던 메일, 재시도할 메일을 찾아서 보냄
 */
@Slf4j
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "mail-batch", name = "enabled", havingValue = "true") // 켜져 있을 때만 동작
public class MailSendScheduler {

    private final MailSendService mailSendService;

    // 앞 실행이 끝난 뒤 1분 쉬고 다시 (겹치지 않음). 서버가 켜지고 30초 뒤부터 시작
    @Scheduled(fixedDelayString = "${mail-batch.send-interval-ms}", initialDelay = 30000)
    // 한 파드만 실행. 끝나자마자 다른 파드가 바로 이어서 돌지 않게 최소 30초 락 유지
    @SchedulerLock(name = "mailSend", lockAtMostFor = "PT10M", lockAtLeastFor = "PT30S")
    public void sendMails() {
        try {
            mailSendService.sendPendingReportMails();
        } catch (Exception e) { // 오류가 나도 스케줄러는 멈추지 않고 다음 실행 계속
            log.error("[MAIL_BATCH] 메일 발송 배치 실패", e);
        }
    }
}