package com.safesiren.backend.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.LocalDate;

/**
 * 에이전트 브리핑 응답 (GET /api/home/agent)
 * - 바깥 필드(date, status)는 camelCase, 블록(home, cases, overview) 안은 AI 가 만든 그대로(snake_case)
 * - 블록이 없거나 버전이 다르면 그 블록만 null
 */
public record AgentBriefingResponse(
        LocalDate date, // 발행일 = DAILY report.report_date
        String status, // DAILY 행이 없으면 "preparing", 있으면 "ready"
        JsonNode home, // HOME_SUMMARY
        JsonNode cases, // AGENT_CASES (report.gaps 제외, 사고마다 content_id 추가)
        JsonNode overview) { // AGENT_OVERVIEW (as_of, quarter, analysis, evidence 만)

    public static final String READY = "ready";
    public static final String PREPARING = "preparing";
}