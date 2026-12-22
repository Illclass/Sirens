package com.safesiren.backend.report.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.dto.ReportItem;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.repository.ReportContentRepository;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.workdomain.repository.WorkDomainRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 리포트 조회 (MAIL-02: 내 메일인지 확인 후 / ADMIN-03: 기획담당자 확인 후 호출)
 * 리포트 본문은 PDF 로 보여 주므로 본문을 조립하지 않고, 제목·요약·함께 볼 소식·PDF 링크만 줌
 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class ReportService {

    private final ReportRepository reportRepository;
    private final ReportContentRepository reportContentRepository;
    private final WorkDomainRepository workDomainRepository;
    private final S3UrlService s3UrlService;

    /** PDF 링크 유효 시간(초) — S3UrlService 의 presigned URL 유효 시간(10분)과 같게 */
    private static final int PDF_EXPIRES_IN_SECONDS = 600;

    /**
     * 리포트 (MAIL-02 의 report, ADMIN-03 응답)
     * - 권한 확인은 하지 않음 → 부르는 쪽이 먼저 확인 (UserMailService: 내 SENT 메일 / ADMIN-03: SecurityConfig 의 ADMIN)
     * - PDF 가 아직 없으면 링크·유효 시간 모두 null (화면은 "준비 중" 안내)
     */
    public ReportDetailResponse getReport(Long reportId) {
        // 1. 리포트 (없으면 404)
        Report report = reportRepository.findById(reportId)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        // 2. 함께 볼 최근 소식 (sort_order 순)
        List<ReportItem> items = reportContentRepository.findItems(reportId);

        // 3. PDF: 키가 있으면 보기·다운로드용 10분 링크, 없으면 링크·유효 시간 모두 null
        String pdfUrl = s3UrlService.presignPdfView(report.getPdfKey()); // 화면 보기용 (키가 null 이면 null)
        String pdfDownloadUrl = s3UrlService.presignDownload(report.getPdfKey(), pdfFileName(report));
        Integer pdfExpiresIn = pdfUrl == null ? null : PDF_EXPIRES_IN_SECONDS;

        return new ReportDetailResponse(
                report.getId(),
                report.getReportType(),
                report.getReportDate(),
                toDomain(report), // 분야 (CUSTOM 만)
                report.getTitle(),
                report.getSummary(),
                items,
                pdfUrl,
                pdfDownloadUrl,
                pdfExpiresIn);
    }

    /** CUSTOM 리포트의 분야 { code, name }. DAILY 는 null */
    private ReportDetailResponse.Domain toDomain(Report report) {
        String code = report.getDomainCode();
        if (code == null) {
            return null; // DAILY
        }
        String name = workDomainRepository.findById(code)
                .map(d -> d.getName())
                .orElse(null); // FK 가 있어 거의 없지만, 못 찾아도 화면이 깨지지 않게
        return new ReportDetailResponse.Domain(code, name);
    }

    /**
     * 다운로드 파일 이름 (메일 첨부 이름과 같은 규칙, 영문만)
     * 예: SIRENS_report_2026-11-26_M5.pdf, 전체 리포트는 SIRENS_report_2026-11-26_ALL.pdf
     */
    private String pdfFileName(Report report) {
        String suffix = report.getDomainCode() == null ? "ALL" : report.getDomainCode();
        return "SIRENS_report_" + report.getReportDate() + "_" + suffix + ".pdf";
    }
}