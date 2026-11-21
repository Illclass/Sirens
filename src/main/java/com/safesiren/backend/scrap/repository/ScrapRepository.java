package com.safesiren.backend.scrap.repository;

import com.safesiren.backend.scrap.entity.Scrap;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ScrapRepository extends JpaRepository<Scrap, Long> {

    // AUTH-04: 저장한 소식 수
    // → SELECT COUNT(*) FROM scrap WHERE user_id = ?
    long countByUserId(Long userId);
}
