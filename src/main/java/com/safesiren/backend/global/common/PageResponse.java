package com.safesiren.backend.global.common;

import java.util.List;
import org.springframework.data.domain.Page;

/**
 * 페이징 공통 응답 — 명세 공통 규칙
 * { items, page, size, totalElements, totalPages }
 * page 는 명세 기준 1부터 (Spring Page 는 0부터라서 +1)
 */
public record PageResponse<T>(
        List<T> items,
        int page,
        int size,
        long totalElements,
        int totalPages) {

    public static <T> PageResponse<T> of(Page<T> page) {
        return new PageResponse<>(
                page.getContent(),
                page.getNumber() + 1,
                page.getSize(),
                page.getTotalElements(),
                page.getTotalPages());
    }
}
