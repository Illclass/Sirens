package com.safesiren.backend.content.entity;

import java.io.Serializable;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.NoArgsConstructor;

/** content_attachment 복합 PK (content_id + attachment_id) */
@NoArgsConstructor
@AllArgsConstructor
@EqualsAndHashCode
public class ContentAttachmentId implements Serializable {

    private Long contentId; // ContentAttachment.contentId 와 이름·타입 동일
    private Long attachmentId; // ContentAttachment.attachmentId 와 이름·타입 동일
}
