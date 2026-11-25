package com.safesiren.backend.source.dto;

/**
 * 법령 버전 키 → 법령 원문 URL (네이티브 쿼리 결과용 인터페이스 프로젝션)
 * 쿼리의 별칭 "lawKey", "sourceUrl" 과 getter 이름이 같아야 값이 들어감
 */
public interface LawSourceUrl {

    String getLawKey(); // law_versions.law_key

    String getSourceUrl(); // source_document.source_url
}
