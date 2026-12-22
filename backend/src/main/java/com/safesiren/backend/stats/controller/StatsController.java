package com.safesiren.backend.stats.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse;
import com.safesiren.backend.stats.service.FatalAccidentStatsService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 재해 통계 API */
@RestController
@RequestMapping("/stats") // WebConfig 가 /api 를 붙여 → /api/stats
@RequiredArgsConstructor
public class StatsController {

    private final FatalAccidentStatsService fatalAccidentStatsService;

    /** STATS-01 중대재해 사망사고 통계: GET /api/stats/fatal-accidents?year=2026&quarter=3 */
    @GetMapping("/fatal-accidents")
    public ResponseEntity<ApiResponse<FatalAccidentStatsResponse>> getFatalAccidents(
            @RequestParam(required = false) Integer year, // 없으면 가장 최근 기간
            @RequestParam(required = false) @Min(1) @Max(4) Integer quarter) { // 누적 분기, 범위 밖이면 400
        return ResponseEntity.ok(ApiResponse.of(fatalAccidentStatsService.getFatalAccidents(year, quarter)));
    }
}
