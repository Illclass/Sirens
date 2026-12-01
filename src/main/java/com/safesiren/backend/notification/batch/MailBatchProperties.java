package com.safesiren.backend.notification.batch;

import java.time.Duration;
import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * application.yml 의 mail-batch 설정값
 * (실행 시각 report-cron, 확인 간격 send-interval-ms 는 @Scheduled 에서 직접 읽음)
 */
@ConfigurationProperties(prefix = "mail-batch")
public record MailBatchProperties(
        String zone, // "오늘" 기준 시간대 (Asia/Seoul)
        int pdfWaitMinutes, // PDF 최대 대기 시간(분)
        int batchSize, // 배치 B 가 한 번에 가져올 메일 수
        int maxAttempts, // 최대 발송 시도 횟수
        List<Integer> retryDelaysMinutes, // n번째 실패 후 기다릴 시간(분)
        int sendingTimeoutMinutes, // SENDING 으로 멈춘 메일을 복구할 기준(분)
        String reportLinkBaseUrl // 프론트 첫 주소(경로 없이). 메일 버튼은 여기에 /#inbox/{notificationId}를 붙임
) {

    /** failedCount 번 실패한 뒤 기다릴 시간 (목록보다 많이 실패하면 마지막 값) */
    public Duration retryDelay(int failedCount) {
        if (retryDelaysMinutes == null || retryDelaysMinutes.isEmpty()) {
            return Duration.ofMinutes(5); // 설정이 비어 있을 때 기본값
        }
        int index = Math.min(Math.max(failedCount, 1), retryDelaysMinutes.size()) - 1;
        return Duration.ofMinutes(retryDelaysMinutes.get(index));
    }
}