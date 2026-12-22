package com.safesiren.backend.report.entity;

/** 리포트 종류 — report.report_type 값 (DB CHECK 제약과 같은 2가지) */
public enum ReportType {
    DAILY, // 전체 리포트: 매일 모든 사람에게 같은 내용 (domain_code 없음)
    CUSTOM // 분야별 리포트: M1~M7 분야마다 따로 (domain_code 있음)
}