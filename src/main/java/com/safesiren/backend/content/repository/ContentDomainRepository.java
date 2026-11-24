package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.entity.ContentDomain;
import com.safesiren.backend.content.entity.ContentDomainId;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ContentDomainRepository extends JpaRepository<ContentDomain, ContentDomainId> {

    /**
     * 소식 하나에 붙은 담당 분야 목록
     * 정렬: PRIMARY 먼저 (문자열 정렬 'PRIMARY' < 'REF'), 같은 역할이면 M1 → M7
     * CONTENT-02~05 상세 응답의 domains 에 사용
     */
    List<ContentDomain> findByContentIdOrderByDomainRoleAscDomainCodeAsc(Long contentId);
}
