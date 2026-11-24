package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.RelatedLawRow;
import com.safesiren.backend.content.entity.ContentLawArticle;
import com.safesiren.backend.content.entity.ContentLawArticleId;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ContentLawArticleRepository extends JpaRepository<ContentLawArticle, ContentLawArticleId> {

    /** CONTENT-06: 소식에 연결된 조문 + 법령 이름 (법령 이름 → 조 순서로 정렬) */
    @Query("""
            select new com.safesiren.backend.content.dto.RelatedLawRow(
                la.id, lv.lawKey, l.name, la.articleNumber, la.articleTitle, la.content)
            from ContentLawArticle cla
            join LawArticle la on la.id = cla.lawArticleId
            join la.lawVersion lv
            join lv.law l
            where cla.contentId = :contentId
            order by l.name, la.articleOrder
            """)
    List<RelatedLawRow> findRelatedLaws(@Param("contentId") Long contentId);
}
