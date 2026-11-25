package com.safesiren.backend.law.repository;

import com.safesiren.backend.law.entity.LegalNotice;
import org.springframework.data.jpa.repository.JpaRepository;

/** 입법·행정예고 조회 (기본 제공 findById(contentId) 사용) */
public interface LegalNoticeRepository extends JpaRepository<LegalNotice, Long> {
}