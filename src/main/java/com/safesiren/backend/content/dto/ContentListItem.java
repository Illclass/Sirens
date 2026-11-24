package com.safesiren.backend.content.dto;

import com.safesiren.backend.content.entity.Content;
import com.safesiren.backend.content.entity.ContentType;
import java.time.OffsetDateTime;

/** CONTENT-01 목록 한 줄 */
public record ContentListItem(
        Long contentId,
        ContentType contentType, // 목록 왼쪽 종류 표시
        String title,
        String preview, // 지금 화면에는 안 보임 (없으면 null)
        OffsetDateTime contentDate) { // "2026-11-18T08:10:00+09:00"

    public static ContentListItem from(Content c) {
        return new ContentListItem(
                c.getId(),
                c.getContentType(),
                c.getTitle(),
                c.getPreview(),
                c.getContentDate());
    }
}
