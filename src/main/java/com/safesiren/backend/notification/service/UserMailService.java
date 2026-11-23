package com.safesiren.backend.notification.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.MailBatchUpdateRequest;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.entity.Notification;
import com.safesiren.backend.notification.repository.NotificationRepository;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 받은 소식(메일함) 서비스 (MAIL-01 ~ MAIL-03) */
@Service
@RequiredArgsConstructor
public class UserMailService {

    private static final String TYPE_DISPATCH = "DISPATCH";
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");

    private final NotificationRepository notificationRepository;

    /** MAIL-01: 받은 메일 목록 조회 */
    @Transactional(readOnly = true)
    public MailListResponse getMyMails(Long userId, int page, int size) {
        if (page < 1 || size < 1 || size > 100) {
            throw new BusinessException(ErrorCode.COMMON_VALIDATION);
        }

        Page<NotificationRepository.MailListProjection> result =
                notificationRepository.findInboxMails(userId, PageRequest.of(page - 1, size));

        List<MailListResponse.Item> items = result.getContent().stream()
                .map(row -> new MailListResponse.Item(
                        row.getNotificationId(),
                        row.getDispatchId(),
                        row.getContentType(),
                        row.getSubject(),
                        toSeoulOffset(row.getReceivedAt()),
                        Boolean.TRUE.equals(row.getIsRead())))
                .toList();

        return new MailListResponse(
                items,
                page,
                size,
                result.getTotalElements(),
                result.getTotalPages());
    }

    /** MAIL-02: 받은 메일 상세 조회 (처음 열면 자동 읽음 처리) */
    @Transactional
    public MailDetailResponse getMyMailDetail(Long userId, Long notificationId) {
        Notification notification = notificationRepository
                .findByIdAndUserIdAndNotificationTypeAndHiddenAtIsNull(notificationId, userId, TYPE_DISPATCH)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        NotificationRepository.MailDetailProjection detail = notificationRepository
                .findInboxMailDetail(notificationId, userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        // 처음 열면 read_at = NOW() 기록 (이미 읽었으면 기존 시각 유지)
        notification.markRead(OffsetDateTime.now(SEOUL));

        List<MailDetailResponse.ContentItem> contents = notificationRepository
                .findDispatchContents(detail.getDispatchId())
                .stream()
                .map(c -> new MailDetailResponse.ContentItem(
                        c.getContentId(),
                        c.getContentType(),
                        c.getTitle(),
                        c.getSummary()))
                .toList();

        return new MailDetailResponse(
                detail.getNotificationId(),
                detail.getDispatchId(),
                detail.getSubject(),
                detail.getSenderName(),
                detail.getSenderEmail(),
                toSeoulOffset(detail.getReceivedAt()),
                detail.getBody(),
                contents);
    }

    /** MAIL-03: 받은 소식 일괄 처리 (READ / UNREAD / DELETE) */
    @Transactional
    public void updateMyMails(Long userId, MailBatchUpdateRequest req) {
        List<Notification> targets = notificationRepository
                .findAllByIdInAndUserIdAndNotificationTypeAndHiddenAtIsNull(
                        req.notificationIds(), userId, TYPE_DISPATCH);

        // 보낸 번호가 전부 내 메일이 아니거나 이미 숨긴 메일이면 404
        if (targets.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }

        OffsetDateTime now = OffsetDateTime.now(SEOUL);
        switch (req.action()) {
            case "READ" -> targets.forEach(n -> n.markRead(now));
            case "UNREAD" -> targets.forEach(Notification::markUnread);
            case "DELETE" -> targets.forEach(n -> n.hide(now));
            default -> throw new BusinessException(ErrorCode.COMMON_VALIDATION);
        }
    }

    private OffsetDateTime toSeoulOffset(Instant instant) {
        return instant == null ? null : instant.atZone(SEOUL).toOffsetDateTime();
    }
}