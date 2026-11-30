package com.safesiren.backend.notification.service;

import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.notification.dto.ReportMailRecipientResponse;
import com.safesiren.backend.notification.dto.ReportMailStatusFilter;
import com.safesiren.backend.notification.dto.ReportMailSummaryResponse;
import com.safesiren.backend.notification.dto.ReportMailSummaryResponse.ReportMailSummary;
import com.safesiren.backend.notification.repository.NotificationRepository;
import com.safesiren.backend.notification.repository.NotificationRepository.ReportMailRecipientRow;
import com.safesiren.backend.notification.repository.NotificationRepository.ReportMailSummaryRow;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.service.ReportService;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 발송 현황: ADMIN-01 리포트별 집계, ADMIN-02 수신자별 내역, ADMIN-03 리포트 본문 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class AdminReportMailService {

    private static final ZoneId ZONE = ZoneId.of("Asia/Seoul"); // "오늘"과 발송 시각의 기준 시간대

    private final NotificationRepository notificationRepository;
    private final ReportRepository reportRepository;
    private final ReportService reportService; // ADMIN-03: MAIL-02 와 같은 리포트 본문 조립 재사용

    /** ADMIN-01: date 가 없으면 최신 발송일 (발송 이력이 없으면 오늘 날짜 기준으로 조회) */
    public ReportMailSummaryResponse getSummary(LocalDate date) {
        LocalDate target = date;
        if (target == null) {
            LocalDate latest = notificationRepository.findLatestReportMailDate();
            target = latest != null ? latest : LocalDate.now(ZONE);
        }

        LocalDate reportDate = target; // 람다 안에서 쓰려고 final 변수로
        List<ReportMailSummary> reports = notificationRepository.findReportMailSummaries(target).stream()
                .map(row -> toSummary(row, reportDate))
                .toList();
        return new ReportMailSummaryResponse(target, reports);
    }

    /** ADMIN-02: 리포트 1건의 수신자별 내역 (리포트가 없으면 404) */
    public PageResponse<ReportMailRecipientResponse> getRecipients(
            Long reportId, ReportMailStatusFilter status, int page, int size) {
        if (!reportRepository.existsById(reportId)) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
        Page<ReportMailRecipientResponse> result = notificationRepository
                .findReportMailRecipients(reportId, status.statuses(), PageRequest.of(page - 1, size)) // 명세는 1부터, Spring 은 0부터
                .map(this::toRecipient);
        return PageResponse.of(result);
    }

    /**
     * ADMIN-03: 리포트 본문 (MAIL-02 의 report 와 같은 모양)
     * - 기획담당자는 모든 분야 리포트를 볼 수 있음 (ADMIN 확인은 SecurityConfig 의 /api/admin/**)
     * - 읽음 처리는 하지 않음: 기획담당자가 열어 봐도 담당자의 읽은 시각이 바뀌면 안 됨
     * - 리포트가 없으면 ReportService 가 404
     */
    public ReportDetailResponse getReport(Long reportId) {
        return reportService.getReport(reportId);
    }

    /** 집계 한 줄 → 응답 한 줄 */
    private ReportMailSummary toSummary(ReportMailSummaryRow row, LocalDate reportDate) {
        return new ReportMailSummary(
                row.getReportId(),
                ReportType.valueOf(row.getReportType()),
                reportDate,
                row.getDomainCode(),
                row.getDomainName(),
                row.getTitle(),
                countOrZero(row.getTotalCount()),
                countOrZero(row.getSentCount()),
                countOrZero(row.getFailedCount()),
                countOrZero(row.getPendingCount()),
                toKst(row.getLastSentAt()),
                countOrZero(row.getReadCount()),
                toKst(row.getLastReadAt()));
    }

    /** 수신자 한 줄 → 응답 한 줄 */
    private ReportMailRecipientResponse toRecipient(ReportMailRecipientRow row) {
        return new ReportMailRecipientResponse(
                row.getNotificationId(),
                row.getUserId(),
                row.getUserName(),
                row.getUserEmail(),
                row.getDomainCode(),
                row.getEmailStatus(),
                row.getEmailLastError(),
                row.getEmailAttemptCount() == null ? 0 : row.getEmailAttemptCount(),
                toKst(row.getEmailedAt()),
                toKst(row.getReadAt()));
    }

    /** DB 시각 → 한국 시간(+09:00), 없으면 null */
    private OffsetDateTime toKst(Instant instant) {
        return instant == null ? null : instant.atZone(ZONE).toOffsetDateTime();
    }

    /** 집계 숫자가 null 이면 0 (count 는 항상 값이 있지만 언박싱 NPE 방지) */
    private long countOrZero(Long count) {
        return count == null ? 0L : count;
    }
}
