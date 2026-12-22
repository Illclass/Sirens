package com.safesiren.backend.law.repository;

import com.safesiren.backend.law.entity.LegalPublicationItem;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

/** 공포된 법령 제·개정 항목 조회 */
public interface LegalPublicationItemRepository extends JpaRepository<LegalPublicationItem, Long> {

    /** 소식의 항목 목록 (item_order 순) */
    List<LegalPublicationItem> findByContentIdOrderByItemOrderAsc(Long contentId);
}