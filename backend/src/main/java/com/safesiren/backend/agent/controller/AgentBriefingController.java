package com.safesiren.backend.agent.controller;

import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.agent.service.AgentBriefingService;
import com.safesiren.backend.global.common.ApiResponse;
import java.time.LocalDate;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 홈 에이전트 모드 API */
@RestController
@RequestMapping("/home") // WebConfig 가 /api 를 붙여 → /api/home
@RequiredArgsConstructor
public class AgentBriefingController {

    private final AgentBriefingService agentBriefingService;

    /** 에이전트 브리핑: GET /api/home/agent?date=2026-11-18 (date 없으면 오늘 KST, 형식이 틀리면 400) */
    @GetMapping("/agent")
    public ResponseEntity<ApiResponse<AgentBriefingResponse>> getAgentBriefing(
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) {
        return ResponseEntity.ok(ApiResponse.of(agentBriefingService.getBriefing(date)));
    }
}