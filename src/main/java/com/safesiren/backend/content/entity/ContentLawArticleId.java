package com.safesiren.backend.content.entity;

import java.io.Serializable;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.NoArgsConstructor;

/** content_law_article 복합 PK (content_id + law_article_id) */
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@EqualsAndHashCode
public class ContentLawArticleId implements Serializable {

    private Long contentId; // ContentLawArticle.contentId 와 이름·타입 동일
    private UUID lawArticleId; // ContentLawArticle.lawArticleId 와 이름·타입 동일
}
