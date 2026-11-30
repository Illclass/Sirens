package com.safesiren.backend.law.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.law.dto.LawDetailResponse;
import com.safesiren.backend.law.service.LawDetailService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 법령 상세 API (입법예고·제·개정·훈령·예규·고시) */
@RestController
@RequestMapping("/laws") // WebConfig 가 /api 를 붙여 → /api/laws
@RequiredArgsConstructor
public class LawController {

    private final LawDetailService lawDetailService;

    /** CONTENT-04 법령 상세 (kind: NOTICE / PUBLICATION / INSTRUCTION) */
    @GetMapping("/{contentId}") // GET /api/laws/1118
    public ResponseEntity<ApiResponse<LawDetailResponse>> getLaw(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(lawDetailService.getLaw(contentId)));
    }
}
