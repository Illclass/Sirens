package com.safesiren.backend.news.dto;

import java.time.OffsetDateTime;

/** CONTENT-03 뉴스 상세 응답 */
public record NewsDetailResponse(
        Long contentId,
        String title, // content.title
        String analysis, // content.analysis (없으면 null)
        OffsetDateTime contentDate, // content.content_date
        String summary, // 기사 요약: 첫 원문 summary → 없으면 content.preview
        String bodyText, // 기사 전문: 공공누리 제1유형일 때만, 아니면 null (저작권)
        String licenseNote, // bodyText 가 있을 때만 "출처 · {기관} (공공누리 제1유형)"
        String sourceUrl // 원문 보기 링크
) {
}
