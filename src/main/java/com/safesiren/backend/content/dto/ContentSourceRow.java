package com.safesiren.backend.content.dto;

import java.time.OffsetDateTime;

/**
 * 소식 + 원문 조회 결과 한 줄 (CONTENT-03~05 공용, Repository → Service 전달용)
 * JPQL 'select new ...' 생성자 표현식에서 쓰므로 인자 순서가 쿼리와 같아야 함
 * 원문이 없으면 documentId 부터 끝까지 null
 */
public record ContentSourceRow(
        Long contentId, // content.content_id
        String title, // content.title
        String analysis, // content.analysis
        String preview, // content.preview (뉴스 요약 대체값)
        OffsetDateTime contentDate, // content.content_date
        Long documentId, // source_document.document_id
        String departmentName, // source_document.department_name
        String bodyText, // source_document.body_text
        String summary, // source_document.summary
        String sourceUrl // source_document.source_url
) {
}
