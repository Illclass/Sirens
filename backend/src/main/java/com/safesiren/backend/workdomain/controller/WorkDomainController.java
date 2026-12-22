package com.safesiren.backend.workdomain.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.workdomain.dto.WorkDomainResponse;
import com.safesiren.backend.workdomain.service.WorkDomainService;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 공통 기준 데이터: 담당 분야 목록 (로그인 필요, SecurityConfig 의 기본 규칙) */
@RestController
@RequestMapping("/domains") // WebConfig 가 /api 를 붙여 → /api/domains
@RequiredArgsConstructor
public class WorkDomainController {

    private final WorkDomainService workDomainService;

    /** COMMON-01: GET /api/domains → { "data": [ { code, name, tasksDescription }, ... ] } */
    @GetMapping
    public ResponseEntity<ApiResponse<List<WorkDomainResponse>>> getDomains() {
        return ResponseEntity.ok(ApiResponse.of(workDomainService.getDomains()));
    }
}