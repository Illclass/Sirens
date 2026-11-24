package com.safesiren.backend.content.entity;

import java.io.Serializable;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.NoArgsConstructor;

/** content_relation 복합 PK (source_content_id + related_content_id) */
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@EqualsAndHashCode
public class ContentRelationId implements Serializable {

    private Long sourceContentId; // ContentRelation.sourceContentId 와 이름·타입 동일
    private Long relatedContentId; // ContentRelation.relatedContentId 와 이름·타입 동일
}