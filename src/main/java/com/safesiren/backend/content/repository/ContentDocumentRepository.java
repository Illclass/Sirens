package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.entity.ContentDocument;
import com.safesiren.backend.content.entity.ContentDocumentId;
import com.safesiren.backend.content.entity.ContentType;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** 소식 ↔ 원문 연결 조회 */
public interface ContentDocumentRepository extends JpaRepository<ContentDocument, ContentDocumentId> {

    /**
     * CONTENT-03~05: 소식 + 원문 (원문 번호 오름차순 → 첫 줄이 첫 원문)
     * 소식이 없거나 종류가 다르면 빈 목록, 원문이 없으면 원문 칸이 null 인 한 줄
     */
    @Query("""
            select new com.safesiren.backend.content.dto.ContentSourceRow(
                c.id, c.title, c.analysis, c.preview, c.contentDate,
                sd.id, sd.departmentName, sd.bodyText, sd.summary, sd.sourceUrl)
            from Content c
            left join ContentDocument cd on cd.contentId = c.id
            left join SourceDocument sd on sd.id = cd.documentId
            where c.id = :contentId
              and c.contentType = :type
            order by cd.documentId asc
            """)
    List<ContentSourceRow> findWithDocuments(@Param("contentId") Long contentId,
            @Param("type") ContentType type);
}