package com.safesiren.backend.agent.dto;

/**
 * 에이전트 브리핑에서 읽는 DAILY 리포트 블록 종류와 지원 버전
 * - AI 가 블록 구조를 바꾸면 version 이 올라감 → 여기 숫자만 바꾸면 됨
 * - 버전이 다르면 그 블록은 null (화면 "준비 중")
 */
public enum AgentBlockKind {
    HOME_SUMMARY(2), // 상단: 보고 대상일·수집 건수 등
    AGENT_CASES(1), // Step 1~3: 사고 분석 보고서 묶음
    AGENT_OVERVIEW(1); // 전체 재해 통계 보기: AI 분석 문장

    private final int version;

    AgentBlockKind(int version) {
        this.version = version;
    }

    public int version() {
        return version;
    }
}