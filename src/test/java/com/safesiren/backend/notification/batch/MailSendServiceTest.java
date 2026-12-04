package com.safesiren.backend.notification.batch;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.global.mail.EmailService;
import com.safesiren.backend.global.mail.EmailService.EmailSendResult;
import com.safesiren.backend.global.s3.S3FileService;
import com.safesiren.backend.notification.entity.Notification;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.util.Optional;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/** 배치 B 메일 발송 테스트: 보내기 직전 확인(중복 발송·정지 수신자 방지) 위주 (DB·메일 서버 없이 가짜 객체로) */
class MailSendServiceTest {

    private final NotificationRepository notificationRepository = mock(NotificationRepository.class);
    private final EmailService emailService = mock(EmailService.class);
    private final S3FileService s3FileService = mock(S3FileService.class);
    private final ReportMailTemplate template = mock(ReportMailTemplate.class);
    private final MailBatchProperties properties = new MailBatchProperties(
            "Asia/Seoul", 60, 50, 4, List.of(5, 15, 60), 15, "http://localhost:5173");
    // 실제 TransactionTemplate 에 가짜 트랜잭션 매니저 → 안의 코드는 그대로 실행됨
    private final TransactionTemplate transactionTemplate =
            new TransactionTemplate(mock(PlatformTransactionManager.class));

    private MailSendService service;

    @BeforeEach
    void setUp() {
        service = new MailSendService(notificationRepository, emailService, s3FileService,
                template, properties, transactionTemplate);
        given(emailService.sendHtmlWithAttachment(anyString(), any(), any(), any(), any()))
                .willReturn(EmailSendResult.ok("msg-1"));
    }

    @Test
    void 보낼_메일이_없으면_아무것도_보내지_않음() {
        given(notificationRepository.findSendableIdsForUpdate(anyInt(), anyInt())).willReturn(List.of());

        service.sendPendingReportMails();

        verify(notificationRepository, never()).markSending(any());
        verifyNoInteractions(emailService);
    }

    @Test
    void 보내기_직전_확인을_통과한_메일만_보냄() {
        givenBatch(1L, 2L);
        given(notificationRepository.claimForSend(1L, 0)).willReturn(1);
        given(notificationRepository.claimForSend(2L, 0)).willReturn(0); // 다른 서버가 복구해 감
        given(notificationRepository.skipInactiveRecipient(2L, 0)).willReturn(0);

        service.sendPendingReportMails();

        verify(emailService, times(1)).sendHtmlWithAttachment(eq("user1@test.com"), any(), any(), any(), any());
        verify(emailService, never()).sendHtmlWithAttachment(eq("user2@test.com"), any(), any(), any(), any());
        verify(notificationRepository).findByIdForUpdate(1L); // 1번만 결과 기록
        verify(notificationRepository, never()).findByIdForUpdate(2L);
    }

    @Test
    void 받는_사람이_정지_탈퇴했으면_보내지_않고_NONE_으로() {
        givenBatch(1L);
        given(notificationRepository.claimForSend(1L, 0)).willReturn(0);
        given(notificationRepository.skipInactiveRecipient(1L, 0)).willReturn(1);

        service.sendPendingReportMails();

        verify(notificationRepository).skipInactiveRecipient(1L, 0);
        verifyNoInteractions(emailService);
        verify(notificationRepository, never()).findByIdForUpdate(any());
    }

    @Test
    void 확인을_통과하면_정지_탈퇴_처리는_하지_않음() {
        givenBatch(1L);
        given(notificationRepository.claimForSend(1L, 0)).willReturn(1);

        service.sendPendingReportMails();

        verify(notificationRepository, never()).skipInactiveRecipient(any(), anyInt());
        verify(emailService).sendHtmlWithAttachment(eq("user1@test.com"), any(), any(), any(), any());
    }

    @Test
    void 이_배치가_잡았을_때의_시도_횟수로_확인함_다른_서버가_다시_잡았으면_건너뜀() {
        // 이 배치가 잡을 때 시도 횟수 2 → 그사이 다른 서버가 복구(+1)해 다시 SENDING 으로 잡았다면 DB 는 3
        given(notificationRepository.findSendableIdsForUpdate(anyInt(), anyInt())).willReturn(List.of(1L));
        given(notificationRepository.findReportMailTargets(List.of(1L))).willReturn(List.of(
                new ReportMailTarget(1L, "user1@test.com", 10L, ReportType.DAILY,
                        LocalDate.of(2026, 12, 3), null, null, "제목", "요약", null, 2)));
        given(notificationRepository.claimForSend(1L, 2)).willReturn(0); // 횟수가 달라 0
        given(notificationRepository.skipInactiveRecipient(1L, 2)).willReturn(0);

        service.sendPendingReportMails();

        verify(notificationRepository).claimForSend(1L, 2); // 잡았을 때의 횟수(2)로 확인
        verifyNoInteractions(emailService); // 다른 서버가 보내므로 이 배치는 안 보냄
    }

    @Test
    void 기록할_때_아직_이_배치가_잡은_그대로면_SENT_로_기록() {
        givenBatch(1L);
        given(notificationRepository.claimForSend(1L, 0)).willReturn(1);
        Notification n = notification("SENDING", 0);
        given(notificationRepository.findByIdForUpdate(1L)).willReturn(Optional.of(n));

        service.sendPendingReportMails();

        assertThat(n.getEmailStatus()).isEqualTo("SENT");
    }

    @Test
    void 발송이_오래_걸려_그사이_다른_서버가_SENT_로_기록했으면_덮어쓰지_않음() {
        givenBatch(1L);
        given(notificationRepository.claimForSend(1L, 0)).willReturn(1);
        given(emailService.sendHtmlWithAttachment(anyString(), any(), any(), any(), any()))
                .willReturn(EmailSendResult.fail("timeout", true)); // 이 배치는 실패했지만
        Notification n = notification("SENT", 1); // 다른 서버가 복구(+1)해서 이미 성공 기록
        given(notificationRepository.findByIdForUpdate(1L)).willReturn(Optional.of(n));

        service.sendPendingReportMails();

        assertThat(n.getEmailStatus()).isEqualTo("SENT"); // RETRY 로 되돌리지 않음
        assertThat(n.getEmailAttemptCount()).isEqualTo(1);
    }

    /** DB 에서 읽은 메일 기록 (엔티티 생성자가 protected 라 테스트에서는 이렇게 만듦) */
    private Notification notification(String status, int attemptCount) {
        Notification n = BeanUtils.instantiateClass(Notification.class);
        ReflectionTestUtils.setField(n, "emailStatus", status);
        ReflectionTestUtils.setField(n, "emailAttemptCount", attemptCount);
        return n;
    }

    /** 이번 배치에 잡힌 메일 번호들 (PDF 없음) */
    private void givenBatch(Long... ids) {
        List<Long> idList = List.of(ids);
        given(notificationRepository.findSendableIdsForUpdate(anyInt(), anyInt())).willReturn(idList);
        given(notificationRepository.findReportMailTargets(idList)).willReturn(idList.stream()
                .map(id -> new ReportMailTarget(id, "user" + id + "@test.com", 10L, ReportType.DAILY,
                        LocalDate.of(2026, 12, 3), null, null, "제목", "요약", null, 0))
                .toList());
    }
}
