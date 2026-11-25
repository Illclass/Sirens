package com.safesiren.backend.source.dto;

/**
 * 뉴스 원문의 공공누리 유형 + 수집 기관 (네이티브 쿼리 결과용 인터페이스 프로젝션)
 * 쿼리의 별칭 "license", "organization" 과 getter 이름이 같아야 값이 들어감
 */
public interface NewsSourceMeta {

    String getLicense(); // source_document.metadata ->> 'license' (예: 'KOGL-1', 없으면 null)

    String getOrganization(); // source_feed.organization (언론사 대체값·출처 문구용)
}