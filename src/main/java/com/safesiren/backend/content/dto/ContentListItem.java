package com.safesiren.backend.content.dto;

import com.safesiren.backend.content.entity.ContentType;
import java.time.OffsetDateTime;
import java.time.ZoneId;

/** CONTENT-01 응답 목록 한 줄 (프론트가 받는 모양) */
public record ContentListItem(
        Long contentId,
        ContentType contentType,
        String title,
        String preview, // 지금 화면에는 안 보임 (없으면 null)
        OffsetDateTime contentDate, // "2026-11-18T08:10:00+09:00"
        String sourceUrl) { // 원문 주소. 사이렌·원문 없음은 null

    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");

    /** DB 결과 한 줄 → 응답 한 줄 (종류는 enum 으로, 시각은 한국 시간으로) */
    public static ContentListItem from(ContentListRow r) {
        return new ContentListItem(
                r.getContentId(),
                ContentType.valueOf(r.getContentType()),
                r.getTitle(),
                r.getPreview(),
                r.getContentDate().atZone(SEOUL).toOffsetDateTime(),
                r.getSourceUrl());
    }
}
