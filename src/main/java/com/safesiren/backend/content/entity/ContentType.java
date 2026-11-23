package com.safesiren.backend.content.entity;

/** 소식 종류 — content.content_type 값 (DB CHECK 제약과 같은 4가지) */
public enum ContentType {
    NEWS, // 뉴스
    LAW, // 입법예고·법령
    MOEL, // 고용노동부 소식
    SIREN // 중대재해 사이렌
}
