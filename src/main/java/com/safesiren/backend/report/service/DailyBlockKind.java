package com.safesiren.backend.report.service;

/**
 * DAILY 리포트 body_paragraphs 안에 AI 일일 배치가 넣는 블록 종류와 백엔드가 아는 버전
 * - AI 가 구조를 바꾸면 version 을 올림 → 여기 숫자만 맞추면 됨 (필드만 늘어나는 변경은 버전 그대로)
 * - 버전이 다른 블록은 읽지 않음 (화면이 모르는 구조로 깨지지 않게)
 */
public enum DailyBlockKind {
    HOME_SUMMARY(2), // 홈 AI 요약 (오늘 소식 요약)
    AGENT_CASES(1), // 사고 분석 보고서 묶음
    AGENT_OVERVIEW(1), // 재해 통계와 전망 (AI 분석 문장 + 통계 숫자)
    AGENT_WEATHER(1); // 날씨별 주의 사고·대비

    private final int version;

    DailyBlockKind(int version) {
        this.version = version;
    }

    public int version() {
        return version;
    }
}