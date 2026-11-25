package com.safesiren.backend.content.controller;

import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.service.ContentRelatedService;
import com.safesiren.backend.content.service.ContentService;
import com.safesiren.backend.global.common.ApiResponse;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import com.safesiren.backend.content.dto.RelatedLawResponse;
import java.util.List;
import org.springframework.web.bind.annotation.PathVariable;
import com.safesiren.backend.content.dto.RelatedContentResponse;

/** 소식 API (전체 최신소식, 연관 법령·뉴스) */
@RestController
@RequestMapping("/contents")
@RequiredArgsConstructor
public class ContentController {

    private final ContentService contentService;
    private final ContentRelatedService contentRelatedService;

    /** CONTENT-01 전체 최신소식 목록: 탭·검색·페이지 */
    @GetMapping // GET /api/contents?type=SIREN&keyword=추락&page=1&size=10
    public ResponseEntity<ApiResponse<ContentListResponse>> getContents(
            @RequestParam(required = false) ContentType type, // 없으면 전체, 잘못된 값이면 400
            @RequestParam(required = false) String keyword, // 없으면 검색 안 함
            @RequestParam(defaultValue = "1") @Min(1) int page,
            @RequestParam(defaultValue = "10") @Min(1) @Max(100) int size) {
        return ResponseEntity.ok(ApiResponse.of(contentService.getContents(type, keyword, page, size)));
    }

    /** CONTENT-06 연관 법령 */
    @GetMapping("/{contentId}/related-laws") // GET /api/contents/1/related-laws
    public ResponseEntity<ApiResponse<List<RelatedLawResponse>>> getRelatedLaws(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(contentRelatedService.getRelatedLaws(contentId)));
    }

    /** CONTENT-07 연관 뉴스 */
    @GetMapping("/{contentId}/related-contents") // GET /api/contents/1/related-contents
    public ResponseEntity<ApiResponse<List<RelatedContentResponse>>> getRelatedContents(
            @PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(contentRelatedService.getRelatedContents(contentId)));
    }
}
