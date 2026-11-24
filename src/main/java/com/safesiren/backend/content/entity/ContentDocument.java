package com.safesiren.backend.content.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 소식 ↔ 원문 연결. 수집 쪽이 채우고 백엔드는 조회만 한다.
 * item_metadata 는 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "content_document")
@IdClass(ContentDocumentId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ContentDocument {

    @Id
    @Column(name = "content_id")
    private Long contentId; // 소식 번호

    @Id
    @Column(name = "document_id")
    private Long documentId; // 원문 번호 (source_document.document_id)

    @Column(name = "item_key", nullable = false, length = 255)
    private String itemKey; // 원문 안에서 이 소식을 구분하는 키
}
