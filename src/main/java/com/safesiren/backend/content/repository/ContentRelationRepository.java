package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.RelatedContentRow;
import com.safesiren.backend.content.entity.ContentRelation;
import com.safesiren.backend.content.entity.ContentRelationId;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** 소식 ↔ 관련 소식 연결 조회 */
public interface ContentRelationRepository extends JpaRepository<ContentRelation, ContentRelationId> {

    /**
     * CONTENT-07: 관련 뉴스 + 첫 번째 원문 링크 (최신순)
     * 관계 종류: RELATED_NEWS(기존) + REPRESENTATIVE_NEWS(수집기가 고른 대표 기사), 유니크 인덱스로 사이렌당 최대 1건
     * 원문이 여러 개면 여러 줄 → documentId 오름차순이라 첫 줄이 첫 원문
     */
    @Query("""
            select new com.safesiren.backend.content.dto.RelatedContentRow(
                c.id, c.contentType, cr.relationType, c.title, c.contentDate, sd.sourceUrl)
            from ContentRelation cr
            join Content c on c.id = cr.relatedContentId
            left join ContentDocument cd on cd.contentId = c.id
            left join SourceDocument sd on sd.id = cd.documentId
            where cr.sourceContentId = :contentId
                and cr.relationType in ('RELATED_NEWS', 'REPRESENTATIVE_NEWS')
            order by c.contentDate desc, c.id desc, cd.documentId asc
            """)
    List<RelatedContentRow> findRelatedNews(@Param("contentId") Long contentId);
}
