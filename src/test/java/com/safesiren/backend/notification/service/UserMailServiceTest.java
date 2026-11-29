package com.safesiren.backend.notification.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.entity.Notification;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.notification.repository.NotificationRepository.InboxCountRow;
import com.safesiren.backend.notification.repository.NotificationRepository.InboxMailRow;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.service.ReportService;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.PageRequest;

/** MAIL-01·02 서비스 테스트 (DB 없이 가짜 Repository) */
@ExtendWith(MockitoExtension.class)
class UserMailServiceTest {

    @Mock
    private NotificationRepository notificationRepository;

    @Mock
    private ReportService reportService;

    @InjectMocks
    private UserMailService userMailService;

    // ===== MAIL-01 목록 =====

    @Test
    void type_ALL_은_null_로_넘김() {
        givenEmptyList();

        userMailService.getMyMails(1L, "ALL", false, 1, 20);

        verify(notificationRepository).findInboxReportMails(eq(1L), isNull(), eq(false), eq(PageRequest.of(0, 20)));
    }

    @ParameterizedTest
    @ValueSource(strings = { "DAILY", "CUSTOM" })
    void type_DAILY_CUSTOM_과_unread_는_그대로_넘김(String type) {
        givenEmptyList();

        userMailService.getMyMails(1L, type, true, 2, 10);

        verify(notificationRepository).findInboxReportMails(eq(1L), eq(type), eq(true), eq(PageRequest.of(1, 10)));
    }

    @ParameterizedTest
    @ValueSource(strings = { "daily", "REPORT", "" })
    void 허용되지_않은_type_은_400(String type) {
        assertThatThrownBy(() -> userMailService.getMyMails(1L, type, false, 1, 20))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_VALIDATION);
        verifyNoInteractions(notificationRepository);
    }

    @ParameterizedTest
    @CsvSource({ "0, 20", "1, 0", "1, 101" })
    void page_size_범위를_벗어나면_400(int page, int size) {
        assertThatThrownBy(() -> userMailService.getMyMails(1L, "ALL", false, page, size))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_VALIDATION);
        verifyNoInteractions(notificationRepository);
    }

    @Test
    void 목록_응답_조립_분야_KST_건수() {
        InboxMailRow daily = row(3010L, 100L, "DAILY", null, null, Instant.parse("2026-11-25T23:20:00Z"), true);
        InboxMailRow custom = row(3011L, 101L, "CUSTOM", "M5", "위험성평가·재해 대응",
                Instant.parse("2026-11-25T23:21:12Z"), false);
        given(notificationRepository.findInboxReportMails(any(), any(), anyBoolean(), any()))
                .willReturn(new PageImpl<>(List.of(daily, custom), PageRequest.of(0, 20), 2));
        given(notificationRepository.countInbox(1L)).willReturn(counts(1, 1, 1));

        MailListResponse res = userMailService.getMyMails(1L, "ALL", false, 1, 20);

        MailListResponse.Item d = res.items().get(0);
        assertThat(d.domain()).isNull(); // DAILY 는 분야 없음
        assertThat(d.isRead()).isTrue();

        MailListResponse.Item c = res.items().get(1);
        assertThat(c.domain()).isEqualTo(new ReportDetailResponse.Domain("M5", "위험성평가·재해 대응"));
        assertThat(c.reportDate()).isEqualTo(LocalDate.of(2026, 11, 26));
        assertThat(c.receivedAt()).isEqualTo(OffsetDateTime.parse("2026-11-26T08:21:12+09:00")); // KST
        assertThat(c.isRead()).isFalse();

        assertThat(res.totalElements()).isEqualTo(2);
        assertThat(res.unreadCount()).isEqualTo(1);
        assertThat(res.countByType()).isEqualTo(new MailListResponse.CountByType(1, 1));
    }

    // ===== MAIL-02 상세 =====

    @Test
    void 내_SENT_메일이_아니면_404() {
        given(notificationRepository.findByIdAndUserIdAndNotificationTypeAndEmailStatusAndHiddenAtIsNull(
                3011L, 1L, "REPORT", "SENT")).willReturn(Optional.empty());

        assertThatThrownBy(() -> userMailService.getMyMailDetail(1L, 3011L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
        verifyNoInteractions(reportService);
    }

    @Test
    void 리포트_번호가_없으면_404() {
        Notification n = mock(Notification.class);
        given(n.getReportId()).willReturn(null); // 가짜 객체는 Long 기본값이 0 이라 직접 null 지정
        givenMail(n);

        assertThatThrownBy(() -> userMailService.getMyMailDetail(1L, 3011L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
        verifyNoInteractions(reportService);
    }

    @Test
    void 리포트가_없으면_404_이고_읽음_처리_안_함() {
        Notification n = mock(Notification.class);
        given(n.getReportId()).willReturn(101L);
        givenMail(n);
        given(reportService.getReport(101L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        assertThatThrownBy(() -> userMailService.getMyMailDetail(1L, 3011L))
                .isInstanceOf(BusinessException.class);
        verify(n, never()).markRead(any());
    }

    @Test
    void 정상이면_읽음_처리하고_리포트_본문을_담음() {
        Notification n = mock(Notification.class);
        given(n.getId()).willReturn(3011L);
        given(n.getReportId()).willReturn(101L);
        given(n.getEmailedAt()).willReturn(OffsetDateTime.parse("2026-11-25T23:21:12Z")); // UTC 로 와도
        givenMail(n);
        ReportDetailResponse report = report();
        given(reportService.getReport(101L)).willReturn(report);

        MailDetailResponse res = userMailService.getMyMailDetail(1L, 3011L);

        verify(n).markRead(any());
        assertThat(res.notificationId()).isEqualTo(3011L);
        assertThat(res.receivedAt()).isEqualTo(OffsetDateTime.parse("2026-11-26T08:21:12+09:00")); // KST 로
        assertThat(res.isRead()).isTrue();
        assertThat(res.report()).isSameAs(report); // ReportService 결과 그대로
    }

    // ===== 도우미 =====

    private void givenEmptyList() {
        given(notificationRepository.findInboxReportMails(any(), any(), anyBoolean(), any()))
                .willReturn(new PageImpl<>(List.of()));
        given(notificationRepository.countInbox(any())).willReturn(counts(0, 0, 0));
    }

    private void givenMail(Notification n) {
        given(notificationRepository.findByIdAndUserIdAndNotificationTypeAndEmailStatusAndHiddenAtIsNull(
                3011L, 1L, "REPORT", "SENT")).willReturn(Optional.of(n));
    }

    private static InboxMailRow row(Long id, Long reportId, String type, String code, String name,
            Instant receivedAt, boolean read) {
        return new InboxMailRow() {
            public Long getNotificationId() { return id; }
            public Long getReportId() { return reportId; }
            public String getReportType() { return type; }
            public LocalDate getReportDate() { return LocalDate.of(2026, 11, 26); }
            public String getDomainCode() { return code; }
            public String getDomainName() { return name; }
            public String getSubject() { return "제목"; }
            public Instant getReceivedAt() { return receivedAt; }
            public Boolean getIsRead() { return read; }
        };
    }

    private static InboxCountRow counts(long unread, long daily, long custom) {
        return new InboxCountRow() {
            public Long getUnreadCount() { return unread; }
            public Long getDailyCount() { return daily; }
            public Long getCustomCount() { return custom; }
        };
    }

    private static ReportDetailResponse report() {
        return new ReportDetailResponse(101L, ReportType.CUSTOM, LocalDate.of(2026, 11, 26),
                new ReportDetailResponse.Domain("M5", "위험성평가·재해 대응"),
                "제목", "요약", "헤드라인", "리드", List.of(), List.of(), List.of(), null, null);
    }
}