package com.safesiren.backend.content.dto;

import com.fasterxml.jackson.annotation.JsonUnwrapped;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.global.common.PageResponse;
import java.util.Map;

/**
 * CONTENT-01 응답
 * { items, page, size, totalElements, totalPages, countByType }
 * 
 * // @JsonUnwrapped: PageResponse 필드를 한 단계 안쪽이 아니라 같은 높이로 펼쳐서 내보냄
 */
public record ContentListResponse(
        @JsonUnwrapped PageResponse<ContentListItem> page,
        Map<ContentType, Long> countByType) { // 탭별 건수, 4종 항상 포함 (0건이면 0)
}
