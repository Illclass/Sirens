package com.safesiren.backend.report.dto;

import com.safesiren.backend.content.entity.ContentType;

/**
 * REPORT-02 "함께 볼 최근 소식" 한 줄 ("종류 · 제목" + 보러가기)
 * ReportContentRepository 의 select new 로 바로 채워짐 (생성자 인자 순서 = 쿼리 select 순서)
 */
public record ReportItem(
        Short sortOrder, // 표시 순서 (report_content.sort_order, SMALLINT)
        Long contentId, // 보러가기 → 소식 상세로 이동할 번호
        ContentType contentType, // NEWS / LAW / MOEL / SIREN → 프론트가 "종류" 로 표시
        String title // 소식 제목
) {
}