package com.safesiren.backend.report.dto;

import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.util.List;

/**
 * 리포트 (MAIL-02 응답의 report, ADMIN-03 응답)
 * 리포트 본문은 PDF 로 보여 줌 → 화면은 pdfUrl 을 iframe 에, 다운로드는 pdfDownloadUrl
 */
public record ReportDetailResponse(
        Long reportId,
        ReportType reportType, // DAILY / CUSTOM
        LocalDate reportDate, // "2026-11-16"
        Domain domain, // DAILY 면 null, CUSTOM 이면 { code, name }
        String title, // 리포트 제목
        String summary, // 요약 (없을 수 있음)
        List<ReportItem> items, // 함께 볼 최근 소식 (sort_order 순, 없으면 [])
        String pdfUrl, // PDF 화면 보기용 S3 임시 링크 (iframe 에 넣으면 바로 열림, pdf_key 없으면 null)
        String pdfDownloadUrl, // PDF 다운로드용 S3 임시 링크: 누르면 바로 저장 (pdf_key 없으면 null)
        Integer pdfExpiresIn // 두 링크의 유효 시간(초) = 600 (pdf_key 없으면 null)
) {

    /** 리포트 분야 { "code": "M5", "name": "위험성평가·재해 대응" } */
    public record Domain(String code, String name) {
    }
}