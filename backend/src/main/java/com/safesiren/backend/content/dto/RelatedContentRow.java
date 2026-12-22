package com.safesiren.backend.content.dto;

import java.time.OffsetDateTime;

/**
 * CONTENT-07 조회 결과 한 줄 (Repository → Service 전달용)
 * JPQL 'select new ...' 생성자 표현식에서 쓰므로 인자 순서가 쿼리와 같아야 함
 * 원문이 여러 개인 소식은 원문 개수만큼 줄이 나옴 → 서비스에서 첫 줄만 남김
 */
public record RelatedContentRow(
        Long contentId, // content.content_id (같은 뉴스 중복 제거용, 응답에는 안 나감)
        String title, // content.title
        OffsetDateTime contentDate, // content.content_date
        String sourceUrl, // source_document.source_url (원문 없으면 null)
        String relationType // content_relation.relation_type (RELATED_NEWS / REPRESENTATIVE_NEWS / VERDICT_NEWS)
) {
}
