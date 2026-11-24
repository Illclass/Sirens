package com.safesiren.backend.siren.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.siren.dto.SirenDetailResponse;
import com.safesiren.backend.siren.service.SirenService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 중대재해 사이렌 API */
@RestController
@RequestMapping("/sirens") // WebConfig 가 /api 를 붙여 → /api/sirens
@RequiredArgsConstructor
public class SirenController {

    private final SirenService sirenService;

    /** CONTENT-02 사이렌 상세 */
    @GetMapping("/{contentId}") // GET /api/sirens/3
    public ResponseEntity<ApiResponse<SirenDetailResponse>> getSiren(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(sirenService.getSiren(contentId)));
    }
}
