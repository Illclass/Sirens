package com.safesiren.backend.moel.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.moel.dto.MoelNoticeDetailResponse;
import com.safesiren.backend.moel.service.MoelNoticeService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 고용노동부 소식 API */
@RestController
@RequestMapping("/moel-notices") // WebConfig 가 /api 를 붙여 → /api/moel-notices
@RequiredArgsConstructor
public class MoelNoticeController {

    private final MoelNoticeService moelNoticeService;

    /** CONTENT-05 고용노동부 소식 상세 */
    @GetMapping("/{contentId}") // GET /api/moel-notices/904
    public ResponseEntity<ApiResponse<MoelNoticeDetailResponse>> getMoelNotice(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(moelNoticeService.getMoelNotice(contentId)));
    }
}