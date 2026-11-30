package com.safesiren.backend.report.dto;

import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.util.List;

/** 리포트 본문 (MAIL-02 응답의 report) */
public record ReportDetailResponse(
        Long reportId,
        ReportType reportType, // DAILY / CUSTOM
        LocalDate reportDate, // "2026-11-16"
        Domain domain, // DAILY 면 null, CUSTOM 이면 { code, name }
        String title, // 날짜 요약 제목
        String summary, // 날짜 요약 설명
        String headline, // 종합 분석 제목
        String lead, // 리드 문단 (LEAD 블록, 없으면 null)
        List<Section> sections, // 분석 항목 (SECTION 블록 순서대로, 없으면 [])
        List<Section> otherSections, // 그 밖에 알아둘 소식 (OTHER 블록 순서대로, 없으면 [])
        List<ReportItem> items, // 함께 볼 최근 소식 (sort_order 순, 없으면 [])
        String pdfUrl, // PDF 화면 보기용 S3 임시 링크 (iframe 에 넣으면 바로 열림, pdf_key 없으면 null)
        String pdfDownloadUrl, // PDF 다운로드용 S3 임시 링크: 누르면 바로 저장 (pdf_key 없으면 null)
        Integer pdfExpiresIn // 두 링크의 유효 시간(초) = 600 (pdf_key 없으면 null)
) {

    /** 리포트 분야 { "code": "M5", "name": "위험성평가·재해 대응" } */
    public record Domain(String code, String name) {
    }

    /** 분석 항목 / 그 밖에 알아둘 소식 한 덩어리 */
    public record Section(
            String title, // 소제목
            String body, // 본문 (문단은 \n\n 으로 구분)
            Image image // 사이렌 원본 사진 (없으면 null → 프론트가 숨김)
    ) {
    }

    /** 사이렌 원본 사진 (누르면 확대) */
    public record Image(
            Long contentId, // 사이렌 소식 번호
            String url, // S3 임시 링크(10분) 또는 외부 원본 주소
            String caption // 사진 설명
    ) {
    }
}