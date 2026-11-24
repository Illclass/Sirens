package com.safesiren.backend.content.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 소식 ↔ 담당 분야(M1~M7) 매핑 — content_domain 테이블 한 줄
 * AI 가 분류 단계에서 채우고 백엔드는 읽기만 한다.
 * created_at 은 백엔드에서 안 써서 매핑하지 않음
 * 연관관계(@ManyToOne) 대신 ID 값만 들고 있음: 상세 응답에 코드만 필요해서 join 이 필요 없음
 */
@Entity
@Table(name = "content_domain")
@IdClass(ContentDomainId.class) // 복합 PK 클래스 지정
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ContentDomain {

    @Id
    @Column(name = "content_id")
    private Long contentId; // 소식 번호

    @Id
    @Column(name = "domain_code", length = 20)
    private String domainCode; // 'M1' ~ 'M7'

    @Enumerated(EnumType.STRING) // DB 'PRIMARY' ↔ DomainRole.PRIMARY
    @Column(name = "domain_role", nullable = false, length = 20)
    private DomainRole domainRole;

    @Column(name = "relevance_note", columnDefinition = "TEXT")
    private String relevanceNote; // 이 분야와 관련된 이유 (없을 수 있음)
}
