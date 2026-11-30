package com.safesiren.backend.workdomain.repository;

import com.safesiren.backend.workdomain.entity.WorkDomain;
import org.springframework.data.jpa.repository.JpaRepository;

/**
 * 담당 분야(M1~M7) 조회
 * - COMMON-01: 전체 목록 (findAll, 코드 순)
 * - MAIL-02·ADMIN-03: CUSTOM 리포트의 분야 이름 (findById)
 */
public interface WorkDomainRepository extends JpaRepository<WorkDomain, String> { // PK = domain_code (문자열)
}
