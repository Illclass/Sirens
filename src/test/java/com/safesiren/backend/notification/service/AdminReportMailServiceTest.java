package com.safesiren.backend.notification.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.ReportMailStatusFilter;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.report.repository.ReportRepository;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;

/** 발송 현황 서비스 단위 테스트 (Spring·DB 없이 Mockito 로만) */
@ExtendWith(MockitoExtension.class)
class AdminReportMailServiceTest {

    @Mock
    private NotificationRepository notificationRepository;

    @Mock
    private ReportRepository reportRepository;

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
}
