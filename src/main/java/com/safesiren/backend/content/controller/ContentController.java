package com.safesiren.backend.content.controller;

import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.dto.RelatedContentResponse;
import com.safesiren.backend.content.dto.RelatedLawResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.service.ContentRelatedService;
import com.safesiren.backend.content.service.ContentService;
import com.safesiren.backend.content.dto.ContentCalendarResponse;
import com.safesiren.backend.global.common.ApiResponse;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 소식 API (전체 최신소식, 연관 법령·뉴스) */
@RestController
@RequestMapping("/contents")
@RequiredArgsConstructor
public class ContentController {

    private final ContentService contentService;
    private final ContentRelatedService contentRelatedService;

    /** CONTENT-01 전체 최신소식 목록 (예: ?date=2026-11-18&size=100) */
    @GetMapping
    public ResponseEntity<ApiResponse<ContentListResponse>> getContents(
            @RequestParam(required = false) ContentType type, // 없으면 전체, 잘못된 값이면 400
            @RequestParam(required = false) String keyword, // 없으면 검색 안 함
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date, // YYYY-MM-DD, 틀리면 400
            @RequestParam(defaultValue = "1") @Min(1) int page,
            @RequestParam(defaultValue = "10") @Min(1) @Max(100) int size) {
        return ResponseEntity.ok(ApiResponse.of(contentService.getContents(type, keyword, date, page, size)));
    }
    
    /** CONTENT-08 홈 달력 월별 수집 건수 (예: ?month=2026-11) */
    @GetMapping("/calendar")
    public ResponseEntity<ApiResponse<ContentCalendarResponse>> getCalendar(
            @RequestParam YearMonth month) { // YYYY-MM 필수. 없거나 틀리면 400 (fieldErrors: month)
        return ResponseEntity.ok(ApiResponse.of(contentService.getCalendar(month)));
    }

    /** CONTENT-06 연관 법령 */
    @GetMapping("/{contentId}/related-laws")
    public ResponseEntity<ApiResponse<List<RelatedLawResponse>>> getRelatedLaws(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(contentRelatedService.getRelatedLaws(contentId)));
    }

    /** CONTENT-07 연관 뉴스 */
    @GetMapping("/{contentId}/related-contents")
    public ResponseEntity<ApiResponse<List<RelatedContentResponse>>> getRelatedContents(
            @PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(contentRelatedService.getRelatedContents(contentId)));
    }
}
