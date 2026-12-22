package com.safesiren.backend.content.dto;

import java.time.OffsetDateTime;

/** CONTENT-07 연관 뉴스 응답 한 줄 */
public record RelatedContentResponse(
        String title, // 제목
        OffsetDateTime contentDate, // 게시 일시 (화면의 날짜 줄)
        String sourceUrl, // 원문 보기 링크 (없으면 null → 프론트는 링크 숨김)
        String relationType // 연결 종류: VERDICT_NEWS 면 '판결 보도', 나머지(RELATED_NEWS·REPRESENTATIVE_NEWS)는 '관련 뉴스'
) {

    public static RelatedContentResponse from(RelatedContentRow row) {
        return new RelatedContentResponse(
                row.title(),
                row.contentDate(),
                row.sourceUrl(),
                row.relationType());
    }
}
