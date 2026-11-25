package com.safesiren.backend.content.dto;

import com.safesiren.backend.content.entity.ContentDomain;
import com.safesiren.backend.content.entity.DomainRole;

/** 담당 분야 한 줄 (CONTENT-02~05 상세 응답의 domains 공통 모양) */
public record DomainItem(
        String code, // 'M2'
        DomainRole role, // PRIMARY / REF (JSON 에는 "PRIMARY" 글자로 나감)
        String relevanceNote // 없으면 null
) {
    public static DomainItem from(ContentDomain cd) {
        return new DomainItem(cd.getDomainCode(), cd.getDomainRole(), cd.getRelevanceNote());
    }
}
