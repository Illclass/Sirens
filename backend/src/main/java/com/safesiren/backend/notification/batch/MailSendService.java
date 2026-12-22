package com.safesiren.backend.notification.batch;

import com.safesiren.backend.global.mail.EmailService;
import com.safesiren.backend.global.mail.EmailService.EmailSendResult;
import com.safesiren.backend.global.s3.S3FileService;
import com.safesiren.backend.notification.repository.NotificationRepository;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 배치 B 의 실제 처리: 멈춘 메일 복구 → 보낼 메일 잡기 → 발송 → 결과 기록
 * 메일 발송(SMTP) 동안 DB 트랜잭션을 열어 두지 않도록 단계마다 짧은 트랜잭션으로 나눔
 * (같은 클래스 안 메서드에 @Transactional 을 붙이면 적용되지 않아서 TransactionTemplate 사용)
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class MailSendService {

    /** EmailService 의 인증 실패 문구 (설정을 고치면 다시 보낼 수 있으므로 재시도 대상으로 봄) */
    private static final String AUTH_FAILED_MESSAGE = "메일 서버 인증에 실패했습니다.";

    private final NotificationRepository notificationRepository;
    private final EmailService emailService;
    private final S3FileService s3FileService;
    private final ReportMailTemplate template;
    private final MailBatchProperties properties;
    private final TransactionTemplate transactionTemplate; // Spring Boot 가 기본으로 만들어 둠

    /** 배치 B 1회 실행 */
    public void sendPendingReportMails() {
        // 1. 멈춘 SENDING 복구 (보내다가 서버가 꺼진 경우)
        Integer recovered = transactionTemplate.execute(status ->
                notificationRepository.recoverStuckSending(
                        properties.sendingTimeoutMinutes(), properties.maxAttempts()));
        if (recovered != null && recovered > 0) {
            log.warn("[MAIL_BATCH] 중단된 메일 {}건 복구", recovered);
        }

        // 2. 보낼 메일 잡기 (잠금 → SENDING 표시를 한 트랜잭션에서)
        List<Long> ids = transactionTemplate.execute(status -> {
            List<Long> found = notificationRepository.findSendableIdsForUpdate(
                    properties.pdfWaitMinutes(), properties.batchSize());
            if (!found.isEmpty()) {
                notificationRepository.markSending(found);
            }
            return found;
        });
        if (ids == null || ids.isEmpty()) {
            return; // 보낼 메일 없음 → 바로 끝
        }

        // 3. 메일마다 발송 → 결과 기록
        List<ReportMailTarget> targets = notificationRepository.findReportMailTargets(ids);
        Map<Long, byte[]> pdfCache = new HashMap<>(); // 같은 리포트 PDF 는 한 번만 내려받음
        int sent = 0;
        for (ReportMailTarget target : targets) {
            if (!claim(target)) {
                continue; // 다른 서버가 가져갔거나 받는 사람이 정지·탈퇴 → 보내지 않음
            }
            EmailSendResult result = send(target, pdfCache);
            transactionTemplate.executeWithoutResult(status -> record(target, result));
            if (result.success()) {
                sent++;
            }
        }
        log.info("[MAIL_BATCH] 리포트 메일 {}건 중 {}건 발송", targets.size(), sent);
    }

    /**
     * 보내기 직전 확인 (한 통마다 짧은 트랜잭션)
     * 50통을 순서대로 보내다 보면 15분(sending-timeout)을 넘길 수 있다. 그동안 다른 서버가 ①에서
     * 아직 안 보낸 메일을 복구(시도 횟수 +1)해 다시 SENDING 으로 잡으면 같은 메일이 두 번 나갈 수 있으므로,
     * 보내기 직전에 "아직 SENDING 이고 시도 횟수가 이 배치가 잡았을 때와 같은지" 확인하고 잠금 시각을 갱신한다.
     */
    private boolean claim(ReportMailTarget target) {
        Long id = target.notificationId();
        int attemptCount = target.attemptCount();
        Integer claimed = transactionTemplate.execute(status -> notificationRepository.claimForSend(id, attemptCount));
        if (claimed != null && claimed > 0) {
            return true;
        }
        Integer skipped = transactionTemplate.execute(status ->
                notificationRepository.skipInactiveRecipient(id, attemptCount));
        if (skipped != null && skipped > 0) {
            log.info("[MAIL_BATCH] notificationId={} 받는 사람이 정지·탈퇴해서 보내지 않음", id);
        } else {
            log.warn("[MAIL_BATCH] notificationId={} 다른 서버가 복구해 가서 건너뜀", id);
        }
        return false;
    }

    /** 메일 1통 발송 (트랜잭션 밖) */
    private EmailSendResult send(ReportMailTarget target, Map<Long, byte[]> pdfCache) {
        byte[] pdf = loadPdf(target, pdfCache);
        try {
            return emailService.sendHtmlWithAttachment(
                    target.email(),
                    template.subject(target),
                    template.body(target, pdf != null),
                    pdf != null ? template.pdfFileName(target) : null, // 둘 다 null 이면 첨부 없이 발송
                    pdf);
        } catch (RuntimeException e) { // 예상 못 한 오류도 재시도 대상으로 기록
            log.error("[MAIL_BATCH] notificationId={} 발송 중 오류", target.notificationId(), e);
            return EmailSendResult.fail("메일 발송 중 오류: " + e.getMessage(), true);
        }
    }

    /** 리포트 PDF (없거나 내려받기 실패면 null → PDF 없이 발송) */
    private byte[] loadPdf(ReportMailTarget target, Map<Long, byte[]> pdfCache) {
        if (target.pdfKey() == null) {
            return null;
        }
        if (pdfCache.containsKey(target.reportId())) {
            return pdfCache.get(target.reportId()); // 실패해서 null 로 넣어 둔 것도 그대로 사용 (같은 실패 반복 방지)
        }
        byte[] pdf = null;
        try {
            pdf = s3FileService.download(target.pdfKey());
        } catch (RuntimeException e) {
            log.warn("[MAIL_BATCH] reportId={} PDF 내려받기 실패 → PDF 없이 발송 ({})",
                    target.reportId(), e.getMessage());
        }
        pdfCache.put(target.reportId(), pdf);
        return pdf;
    }

    /**
     * 결과 기록 (트랜잭션 안: 엔티티 값을 바꾸면 끝날 때 자동 저장)
     * 행을 잠가서 읽고, 아직 이 배치가 잡은 그대로(SENDING + 같은 시도 횟수)일 때만 기록한다.
     * (잠금은 이 트랜잭션이 끝날 때 풀림 → 확인과 저장 사이에 다른 서버가 끼어들 수 없음)
     */
    private void record(ReportMailTarget target, EmailSendResult result) {
        Long notificationId = target.notificationId();
        notificationRepository.findByIdForUpdate(notificationId).ifPresent(notification -> { // 행 잠금
            if (!"SENDING".equals(notification.getEmailStatus())
                    || !Objects.equals(notification.getEmailAttemptCount(), target.attemptCount())) {
                log.warn("[MAIL_BATCH] notificationId={} 다른 서버가 이미 처리해서 결과를 기록하지 않음 (상태 {})",
                        notificationId, notification.getEmailStatus());
                return;
            }
            if (result.success()) {
                notification.markSent(result.messageId(), result.sentAt());
                return;
            }
            boolean retryable = result.retryable() || AUTH_FAILED_MESSAGE.equals(result.errorMessage());
            int attempts = notification.getEmailAttemptCount() + 1; // 이번 시도 포함
            if (retryable && attempts < properties.maxAttempts()) {
                OffsetDateTime nextRetryAt = OffsetDateTime.now().plus(properties.retryDelay(attempts));
                notification.markRetry(result.errorMessage(), nextRetryAt);
            } else {
                notification.markFailed(result.errorMessage()); // 주소 오류 또는 시도 횟수 다 씀
                log.warn("[MAIL_BATCH] notificationId={} 최종 실패: {}", notificationId, result.errorMessage());
            }
        });
    }
}