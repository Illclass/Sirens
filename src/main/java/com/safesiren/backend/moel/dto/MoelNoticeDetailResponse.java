package com.safesiren.backend.moel.dto;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.dto.DomainItem;
import java.time.OffsetDateTime;
import java.util.List;

/** CONTENT-05 고용노동부 소식 상세 응답 */
public record MoelNoticeDetailResponse(
        Long contentId,
        String title, // content.title
        String analysis, // content.analysis (없으면 null)
        String departmentName, // 첫 원문의 담당 부서 (없으면 null)
        OffsetDateTime contentDate, // content.content_date
        String bodyText, // 첫 원문 본문 (없으면 null)
        String summary, // 첫 원문 요약 (없으면 null)
        String sourceUrl, // 원문 보기 링크 (없으면 null)
        List<AttachmentItem> attachments, // 없으면 []
        List<DomainItem> domains // 담당 분야 (PRIMARY 먼저, 없으면 [])
) {
}