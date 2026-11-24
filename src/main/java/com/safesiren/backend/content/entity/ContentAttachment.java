package com.safesiren.backend.content.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 소식 ↔ 첨부파일 연결. 수집 쪽이 채우고 백엔드는 조회만 한다. */
@Entity
@Table(name = "content_attachment")
@IdClass(ContentAttachmentId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ContentAttachment {

    @Id
    @Column(name = "content_id")
    private Long contentId; // 소식 번호

    @Id
    @Column(name = "attachment_id")
    private Long attachmentId; // 첨부파일 번호 (document_attachment.attachment_id)
}
