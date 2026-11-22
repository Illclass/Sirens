package com.safesiren.backend.scrap.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

/** 스크랩 (홈 위젯 별표 저장) — scrap 테이블 한 줄 */
@Entity
@Table(name = "scrap")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EntityListeners(AuditingEntityListener.class) // 저장 시각(created_at)을 자동으로 채워줌
public class Scrap {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "scrap_id")
    private Long id;

    @Column(name = "user_id", nullable = false) // 누가 저장했는지
    private Long userId;

    @Column(name = "content_id", nullable = false) // 어떤 소식을 저장했는지
    private Long contentId;

    @CreatedDate // 처음 저장할 때 현재 시각 자동 기록
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;
}
