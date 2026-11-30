package com.safesiren.backend.notification.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.service.ReportService;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.ReportMailStatusFilter;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.notification.repository.NotificationRepository.ReportMailRecipientRow;
import com.safesiren.backend.notification.repository.NotificationRepository.ReportMailSummaryRow;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;

/** 발송 현황 서비스 단위 테스트 (Spring·DB 없이 Mockito 로만) */
@ExtendWith(MockitoExtension.class)
class AdminReportMailServiceTest {

    @Mock
    private NotificationRepository notificationRepository;

    @Mock
    private ReportRepository reportRepository;

    @Mock
    private ReportService reportService;

    @InjectMocks
    private AdminReportMailService adminReportMailService;

    // ===== ADMIN-01: 기본 날짜 =====

    @Test
    void date가_있으면_그_날짜로_조회() {
        LocalDate date = LocalDate.of(2026, 11, 20);
        given(notificationRepository.findReportMailSummaries(date)).willReturn(List.of());

        var result = adminReportMailService.getSummary(date);

        assertThat(result.date()).isEqualTo(date);
        verify(notificationRepository, never()).findLatestReportMailDate(); // 최신 발송일은 안 찾음
    }

    @Test
    void date가_없으면_최신_발송일로_조회() {
        LocalDate latest = LocalDate.of(2026, 11, 26);
        given(notificationRepository.findLatestReportMailDate()).willReturn(latest);
        given(notificationRepository.findReportMailSummaries(latest)).willReturn(List.of());

        var result = adminReportMailService.getSummary(null);

        assertThat(result.date()).isEqualTo(latest);
    }

    @Test
    void 발송_이력이_없으면_오늘_날짜로_조회() {
        LocalDate today = LocalDate.now(ZoneId.of("Asia/Seoul"));
        given(notificationRepository.findLatestReportMailDate()).willReturn(null);
        given(notificationRepository.findReportMailSummaries(today)).willReturn(List.of());

        var result = adminReportMailService.getSummary(null);

        assertThat(result.date()).isEqualTo(today);
    }

    // ===== ADMIN-02 =====

    @Test
    void 리포트가_없으면_404_예외() {
        given(reportRepository.existsById(999L)).willReturn(false);

        assertThatThrownBy(() -> adminReportMailService.getRecipients(999L, ReportMailStatusFilter.ALL, 1, 20))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
        verify(notificationRepository, never()).findReportMailRecipients(anyLong(), any(), any());
    }

    @Test
    void page는_1부터_받아서_0부터로_바꿔_조회() {
        given(reportRepository.existsById(101L)).willReturn(true);
        given(notificationRepository.findReportMailRecipients(101L, List.of("FAILED", "UNKNOWN"), PageRequest.of(1, 20)))
                .willReturn(Page.empty(PageRequest.of(1, 20)));

        var result = adminReportMailService.getRecipients(101L, ReportMailStatusFilter.FAILED, 2, 20);

        assertThat(result.page()).isEqualTo(2); // 응답은 다시 1부터
        verify(notificationRepository).findReportMailRecipients(101L, List.of("FAILED", "UNKNOWN"), PageRequest.of(1, 20));
    }

    // ===== 읽음 정보 =====

    @Test
    void 요약에_마지막_읽은_시각을_한국시간으로_담음() {
        LocalDate date = LocalDate.of(2026, 11, 26);
        given(notificationRepository.findReportMailSummaries(date))
                .willReturn(List.of(summaryRow(1L, Instant.parse("2026-11-26T00:12:30Z"))));

        var report = adminReportMailService.getSummary(date).reports().get(0);

        assertThat(report.readCount()).isEqualTo(1);
        assertThat(report.lastReadAt()).isEqualTo(OffsetDateTime.parse("2026-11-26T09:12:30+09:00")); // KST
    }

    @Test
    void 아무도_안_읽었으면_lastReadAt_null() {
        LocalDate date = LocalDate.of(2026, 11, 26);
        given(notificationRepository.findReportMailSummaries(date)).willReturn(List.of(summaryRow(0L, null)));

        var report = adminReportMailService.getSummary(date).reports().get(0);

        assertThat(report.readCount()).isZero();
        assertThat(report.lastReadAt()).isNull();
    }

    @Test
    void 수신자별_읽은_시각을_한국시간으로_담음() {
        given(reportRepository.existsById(102L)).willReturn(true);
        given(notificationRepository.findReportMailRecipients(eq(102L), any(), any()))
                .willReturn(new PageImpl<>(List.of(recipientRow(Instant.parse("2026-11-26T00:12:30Z"))),
                        PageRequest.of(0, 20), 1));

        var item = adminReportMailService.getRecipients(102L, ReportMailStatusFilter.ALL, 1, 20).items().get(0);

        assertThat(item.readAt()).isEqualTo(OffsetDateTime.parse("2026-11-26T09:12:30+09:00"));
    }

    // ===== ADMIN-03 리포트 본문 =====

    @Test
    void 리포트_본문은_ReportService_결과를_그대로_주고_읽음_처리는_안_함() {
        ReportDetailResponse report = new ReportDetailResponse(102L, ReportType.CUSTOM, LocalDate.of(2026, 11, 26),
                new ReportDetailResponse.Domain("M1", "경영·KPI"), "제목", null, null, null,
                List.of(), List.of(), List.of(), null, null, null);
        given(reportService.getReport(102L)).willReturn(report);

        assertThat(adminReportMailService.getReport(102L)).isSameAs(report);
        verifyNoInteractions(notificationRepository); // 메일(notification)을 건드리지 않음 = 읽음 처리 안 함
    }

    @Test
    void 리포트가_없으면_404_를_그대로_던짐() {
        given(reportService.getReport(999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        assertThatThrownBy(() -> adminReportMailService.getReport(999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    // ===== 도우미 =====

    /** 가짜 집계 한 줄 (M1 리포트, 1명에게 발송 성공) */
    private static ReportMailSummaryRow summaryRow(Long readCount, Instant lastReadAt) {
        return new ReportMailSummaryRow() {
            public Long getReportId() { return 102L; }
            public String getReportType() { return "CUSTOM"; }
            public String getDomainCode() { return "M1"; }
            public String getDomainName() { return "경영·KPI"; }
            public String getTitle() { return "제목"; }
            public Long getTotalCount() { return 1L; }
            public Long getSentCount() { return 1L; }
            public Long getFailedCount() { return 0L; }
            public Long getPendingCount() { return 0L; }
            public Instant getLastSentAt() { return Instant.parse("2026-11-25T23:21:12Z"); }
            public Long getReadCount() { return readCount; }
            public Instant getLastReadAt() { return lastReadAt; }
        };
    }

    /** 가짜 수신자 한 줄 */
    private static ReportMailRecipientRow recipientRow(Instant readAt) {
        return new ReportMailRecipientRow() {
            public Long getNotificationId() { return 3011L; }
            public Long getUserId() { return 2L; }
            public String getUserName() { return "담당자"; }
            public String getUserEmail() { return "m1@example.com"; }
            public String getDomainCode() { return "M1"; }
            public String getEmailStatus() { return "SENT"; }
            public String getEmailLastError() { return null; }
            public Integer getEmailAttemptCount() { return 1; }
            public Instant getEmailedAt() { return Instant.parse("2026-11-25T23:21:12Z"); }
            public Instant getReadAt() { return readAt; }
        };
    }
}
