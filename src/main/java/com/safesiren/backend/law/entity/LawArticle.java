package com.safesiren.backend.law.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 버전별 법령 조문. 수집 쪽이 채우고 백엔드는 조회만 한다.
 * article_key(수집용 키), article_effective_date, embedding(AI 검색용 벡터)은 안 써서 매핑하지
 * 않음
 */
@Entity
@Table(name = "law_articles")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LawArticle {

    @Id
    @Column(name = "id")
    private UUID id; // 조문 ID (응답의 lawArticleId)

    @ManyToOne(fetch = FetchType.LAZY) // N:1 (조문 여러 개 → 법령 버전 하나)
    @JoinColumn(name = "law_key", nullable = false)
    private LawVersion lawVersion;

    @Column(name = "article_order", nullable = false)
    private Integer articleOrder; // 법령 안에서의 조 순서 (정렬 기준)

    @Column(name = "article_number", length = 100)
    private String articleNumber; // 조 번호 (예: '제42조')

    @Column(name = "article_title", columnDefinition = "TEXT")
    private String articleTitle; // 조 제목 (예: '추락의 방지')

    @Column(name = "content", columnDefinition = "TEXT")
    private String content; // 조문 내용
}
