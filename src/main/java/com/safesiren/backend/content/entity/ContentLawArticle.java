package com.safesiren.backend.content.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 소식 ↔ 관련 법조문 연결 (사이렌·뉴스 상세의 '법령·기준'). AI 쪽이 채우고 백엔드는 조회만 한다.
 * created_at 은 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "content_law_article")
@IdClass(ContentLawArticleId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ContentLawArticle {

    @Id
    @Column(name = "content_id")
    private Long contentId; // 소식 번호

    @Id
    @Column(name = "law_article_id")
    private UUID lawArticleId; // 조문 ID (law_articles.id)
}
