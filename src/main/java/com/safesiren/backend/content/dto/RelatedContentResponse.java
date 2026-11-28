package com.safesiren.backend.content.dto;

import com.safesiren.backend.content.entity.ContentType;
import java.time.OffsetDateTime;

/** CONTENT-07 연관 뉴스 응답 한 줄 */
public record RelatedContentResponse(
        Long relatedContentId, // 관련 소식 번호 (앱 안 상세 이동용)
        ContentType relatedContentType, // 예: NEWS
        String relationType, // RELATED_NEWS 또는 REPRESENTATIVE_NEWS
        String title, // 제목
        OffsetDateTime contentDate, // 게시 일시 (화면의 날짜 줄)
        String sourceUrl // 원문 보기 링크 (없으면 null → 프론트는 링크 숨김)
) {

    public static RelatedContentResponse from(RelatedContentRow row) {
        return new RelatedContentResponse(
                row.contentId(),
                row.contentType(),
                row.relationType(),
                row.title(),
                row.contentDate(),
                row.sourceUrl());
    }
}
