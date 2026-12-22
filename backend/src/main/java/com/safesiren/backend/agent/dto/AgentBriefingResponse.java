package com.safesiren.backend.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.LocalDate;

/**
 * 에이전트 브리핑 응답 (GET /api/home/agent)
 * - 바깥 필드(date, status)만 백엔드가 만들고, 블록 4개는 AI 배치가 만든 그대로 (가공 없음, snake_case)
 * - 블록이 없거나 버전이 다르면 그 블록만 null (화면 "준비 중", cases 가 null 이면 사고 없는 날 화면)
 */
public record AgentBriefingResponse(
        LocalDate date, // 발행일 = DAILY report.report_date
        String status, // DAILY 행이 없으면 "preparing", 있으면 "ready"
        JsonNode home, // HOME_SUMMARY (v2): 오늘 소식 요약
        JsonNode cases, // AGENT_CASES (v1): 사고 분석 보고서 묶음
        JsonNode overview, // AGENT_OVERVIEW (v1): 재해 통계와 전망 (data 포함)
        JsonNode weather) { // AGENT_WEATHER (v1): 날씨별 대비

    public static final String READY = "ready";
    public static final String PREPARING = "preparing";
}