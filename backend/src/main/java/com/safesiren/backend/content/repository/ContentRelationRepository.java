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
     * 관계 종류: RELATED_NEWS(기존) + REPRESENTATIVE_NEWS(수집기가 고른 대표 기사, 사이렌당 최대 1건)
     *          + VERDICT_NEWS(AI 가 연결한 송치·기소·판결 기사)
     * 사이렌의 대표 기사에서도 같은 사이렌의 판결 보도를 조회한다.
     * 종류를 같이 돌려줘서 프론트가 '관련 뉴스'와 '판결 보도'를 나눠 그림
     * 원문이 여러 개면 여러 줄 → documentId 오름차순이라 첫 줄이 첫 원문
     */
    @Query("""
            select new com.safesiren.backend.content.dto.RelatedContentRow(
                c.id, c.title, c.contentDate, sd.sourceUrl, cr.relationType)
            from ContentRelation cr
            join Content c on c.id = cr.relatedContentId
            left join ContentDocument cd on cd.contentId = c.id
            left join SourceDocument sd on sd.id = cd.documentId
            where (cr.sourceContentId = :contentId
                    and cr.relationType in ('RELATED_NEWS', 'REPRESENTATIVE_NEWS', 'VERDICT_NEWS'))
                or (cr.relationType = 'VERDICT_NEWS' and cr.relatedContentId <> :contentId and exists (
                    select 1
                    from ContentRelation accidentNews
                    join Content accident on accident.id = accidentNews.sourceContentId
                    where accidentNews.relatedContentId = :contentId
                        and accidentNews.sourceContentId = cr.sourceContentId
                        and accidentNews.relationType = 'REPRESENTATIVE_NEWS'
                        and accident.contentType = com.safesiren.backend.content.entity.ContentType.SIREN
                ))
            order by c.contentDate desc, c.id desc, cd.documentId asc
            """)
    List<RelatedContentRow> findRelatedNews(@Param("contentId") Long contentId);
}
