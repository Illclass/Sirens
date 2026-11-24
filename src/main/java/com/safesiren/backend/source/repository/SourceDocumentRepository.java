package com.safesiren.backend.source.repository;

import com.safesiren.backend.source.dto.LawSourceUrl;
import com.safesiren.backend.source.dto.NewsSourceMeta;
import com.safesiren.backend.source.entity.SourceDocument;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** 원문 게시글 조회 */
public interface SourceDocumentRepository extends JpaRepository<SourceDocument, Long> {

    /**
     * CONTENT-06: 법령 버전 키들 → 법령 원문 URL
     * lawKeys 는 비어 있으면 안 됨 (빈 IN () 은 SQL 오류) → 서비스에서 빈 목록이면 호출 안 함
     */
    @Query(value = """
            select sd.metadata ->> 'law_key' as "lawKey",
                   sd.source_url             as "sourceUrl"
            from source_document sd
            where sd.document_kind = 'law_original'
              and sd.metadata ->> 'law_key' in (:lawKeys)
            """, nativeQuery = true)
    List<LawSourceUrl> findLawSourceUrls(@Param("lawKeys") Collection<String> lawKeys);

    /**
     * CONTENT-03: 뉴스 원문의 공공누리 유형 + 수집 기관
     * 원문이 없으면 빈 Optional
     */
    @Query(value = """
            select sd.metadata ->> 'license' as "license",
                   sf.organization           as "organization"
            from source_document sd
            join source_feed sf on sf.feed_id = sd.feed_id
            where sd.document_id = :documentId
            """, nativeQuery = true)
    Optional<NewsSourceMeta> findNewsSourceMeta(@Param("documentId") Long documentId);
}
