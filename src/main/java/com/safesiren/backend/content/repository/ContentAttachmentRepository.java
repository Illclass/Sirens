package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.entity.ContentAttachment;
import com.safesiren.backend.content.entity.ContentAttachmentId;
import com.safesiren.backend.source.entity.DocumentAttachment;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** 소식 ↔ 첨부파일 연결 조회 */
public interface ContentAttachmentRepository extends JpaRepository<ContentAttachment, ContentAttachmentId> {

    /** 소식에 연결된 첨부파일 (첨부파일 번호 순) */
    @Query("""
            select da
            from ContentAttachment ca
            join DocumentAttachment da on da.id = ca.attachmentId
            where ca.contentId = :contentId
            order by da.id
            """)
    List<DocumentAttachment> findAttachments(@Param("contentId") Long contentId);
}