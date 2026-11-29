package com.safesiren.backend.notification.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.entity.Notification;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.notification.repository.NotificationRepository.InboxCountRow;
import com.safesiren.backend.notification.repository.NotificationRepository.InboxMailRow;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.service.ReportService;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 받은 소식 서비스 (MAIL-01 목록, MAIL-02 상세) */
@Service
@RequiredArgsConstructor
public class UserMailService {

    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final String TYPE_REPORT = "REPORT";
    private static final String STATUS_SENT = "SENT";
    private static final Set<String> REPORT_TYPES = Set.of("DAILY", "CUSTOM");

    private final NotificationRepository notificationRepository;
    private final ReportService reportService;

    /** MAIL-01: 받은 소식 목록 */
    @Transactional(readOnly = true)
    public MailListResponse getMyMails(Long userId, String type, boolean unread, int page, int size) {
        if (page < 1 || size < 1 || size > 100) {
            throw new BusinessException(ErrorCode.COMMON_VALIDATION);
        }
        String reportType = toReportType(type); // ALL → null

        Page<InboxMailRow> result = notificationRepository.findInboxReportMails(
                userId, reportType, unread, PageRequest.of(page - 1, size));
        InboxCountRow counts = notificationRepository.countInbox(userId); // 필터 없이 전체

        List<MailListResponse.Item> items = result.getContent().stream()
                .map(this::toItem)
                .toList();

        return new MailListResponse(
                items,
                page,
                size,
                result.getTotalElements(),
                result.getTotalPages(),
                counts.getUnreadCount(),
                new MailListResponse.CountByType(counts.getDailyCount(), counts.getCustomCount()));
    }

    /** MAIL-02: 받은 소식 상세 (처음 열면 읽음 처리) */
    @Transactional
    public MailDetailResponse getMyMailDetail(Long userId, Long notificationId) {
        // 1. 내 SENT 리포트 메일만 (남의 것·미발송·실패는 404)
        Notification notification = notificationRepository
                .findByIdAndUserIdAndNotificationTypeAndEmailStatusAndHiddenAtIsNull(
                        notificationId, userId, TYPE_REPORT, STATUS_SENT)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));
        if (notification.getReportId() == null) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }

        // 2. 리포트 본문 (없으면 404 → 읽음 처리 안 함)
        ReportDetailResponse report = reportService.getReport(notification.getReportId());

        // 3. 읽음 처리 (이미 읽었으면 기존 시각 유지)
        notification.markRead(OffsetDateTime.now(SEOUL));

        return new MailDetailResponse(
                notification.getId(),
                toSeoul(notification.getEmailedAt()),
                true,
                report);
    }

    /** ALL → null, DAILY·CUSTOM → 그대로, 그 밖은 400 */
    private String toReportType(String type) {
        if (type == null || "ALL".equals(type)) {
            return null;
        }
        if (!REPORT_TYPES.contains(type)) {
            throw new BusinessException(ErrorCode.COMMON_VALIDATION);
        }
        return type;
    }

    private MailListResponse.Item toItem(InboxMailRow row) {
        ReportDetailResponse.Domain domain = row.getDomainCode() == null
                ? null // DAILY
                : new ReportDetailResponse.Domain(row.getDomainCode(), row.getDomainName());
        return new MailListResponse.Item(
                row.getNotificationId(),
                row.getReportId(),
                row.getReportType(),
                row.getReportDate(),
                domain,
                row.getSubject(),
                toSeoul(row.getReceivedAt()),
                Boolean.TRUE.equals(row.getIsRead()));
    }

    private OffsetDateTime toSeoul(Instant instant) {
        return instant == null ? null : instant.atZone(SEOUL).toOffsetDateTime();
    }

    private OffsetDateTime toSeoul(OffsetDateTime time) {
        return time == null ? null : time.atZoneSameInstant(SEOUL).toOffsetDateTime();
    }
}