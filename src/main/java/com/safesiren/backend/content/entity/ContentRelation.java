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
 * 소식 ↔ 관련 소식 연결 (사이렌 상세 하단 '관련 뉴스'). AI 쪽이 채우고 백엔드는 조회만 한다.
 * 방향: source_content_id = 보고 있는 소식, related_content_id = 관련 뉴스 (AI 팀 확인 필요)
 * created_at 은 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "content_relation")
@IdClass(ContentRelationId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ContentRelation {

    @Id
    @Column(name = "source_content_id")
    private Long sourceContentId; // 보고 있는 소식

    @Id
    @Column(name = "related_content_id")
    private Long relatedContentId; // 관련 소식

    @Column(name = "relation_type", nullable = false, length = 50)
    private String relationType; // 관계 종류: 'RELATED_NEWS'(기존) 또는 'REPRESENTATIVE_NEWS'(대표 기사)
}
