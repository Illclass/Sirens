package com.safesiren.backend.content.entity;

import java.io.Serializable;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.EqualsAndHashCode;
import lombok.NoArgsConstructor;

/**
 * content_domain 복합 PK (content_id + domain_code)
 * JPA 규칙: Serializable 구현 + 기본 생성자 + equals/hashCode 필수
 * (JPA 가 "같은 행인지" 비교할 때 equals/hashCode 를 씀)
 */
@NoArgsConstructor(access = AccessLevel.PROTECTED) // JPA 용 빈 생성자
@AllArgsConstructor // new ContentDomainId(1L, "M2") 처럼 직접 만들 때
@EqualsAndHashCode // 두 필드 값이 같으면 같은 키로 판단
public class ContentDomainId implements Serializable {

    private Long contentId; // ContentDomain.contentId 와 이름·타입 동일해야 함
    private String domainCode; // ContentDomain.domainCode 와 이름·타입 동일해야 함
}
