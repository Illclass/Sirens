package com.safesiren.backend.content.entity;

/** 소식 ↔ 담당 분야 관계의 역할 — content_domain.domain_role 값 (DB CHECK 제약과 같은 2가지) */
public enum DomainRole {
    PRIMARY, // 주 담당 (게시글당 최대 1개)
    REF // 참조 담당
}
