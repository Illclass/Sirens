package com.safesiren.backend.widget.repository;

import com.safesiren.backend.widget.entity.UserWidget;
import org.springframework.data.jpa.repository.JpaRepository;

// JpaRepository<엔티티, PK타입>을 상속하면 save, findById, delete 같은 기본 기능이 자동으로 생김
public interface UserWidgetRepository extends JpaRepository<UserWidget, Long> {

    // AUTH-04: 구독 위젯 수 (is_enabled = TRUE, SAVED 포함)
    // → SELECT COUNT(*) FROM user_widget WHERE user_id = ? AND is_enabled = TRUE
    long countByUserIdAndEnabledTrue(Long userId);
}
