package com.safesiren.backend.content.dto;

import java.util.UUID;

/**
 * CONTENT-06 조회 결과 한 줄 (Repository → Service 전달용, 응답에는 직접 안 나감)
 * JPQL 'select new ...' 생성자 표현식에서 쓰므로 인자 순서가 쿼리와 같아야 함
 */
public record RelatedLawRow(
        UUID lawArticleId, // law_articles.id
        String lawKey, // law_versions.law_key
        String lawName, // laws.law_name
        String articleNumber, // law_articles.article_number
        String articleTitle, // law_articles.article_title (원래 조 제목)
        String content // law_articles.content
) {
}
