package com.safesiren.backend.content.entity;

import java.io.Serializable;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.NoArgsConstructor;

/** content_document 복합 PK (content_id + document_id) */
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@EqualsAndHashCode
public class ContentDocumentId implements Serializable {

    private Long contentId; // ContentDocument.contentId 와 이름·타입 동일
    private Long documentId; // ContentDocument.documentId 와 이름·타입 동일
}
