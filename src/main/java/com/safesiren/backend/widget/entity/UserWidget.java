package com.safesiren.backend.widget.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.springframework.data.annotation.LastModifiedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

/** 홈 위젯 (사용자당 종류별 1개, 5종 고정) — user_widget 테이블 한 줄 */
@Entity // "이 클래스는 DB 테이블과 연결된다"
@Table(name = "user_widget") // 연결할 테이블 이름
@Getter // 모든 필드의 getXxx() 메서드를 Lombok이 만들어 줌
@NoArgsConstructor(access = AccessLevel.PROTECTED) // JPA가 쓰는 빈 생성자 (밖에서 함부로 new 못 하게 protected)
@EntityListeners(AuditingEntityListener.class) // 수정 시각(updated_at)을 자동으로 채워줌
public class UserWidget {

    @Id // 기본키(PK)
    @GeneratedValue(strategy = GenerationType.IDENTITY) // DB가 번호를 자동으로 매김
    @Column(name = "widget_id")
    private Long id;

    @Column(name = "user_id", nullable = false) // 누구의 위젯인지
    private Long userId;

    @Enumerated(EnumType.STRING) // enum을 "NEWS" 같은 글자로 저장
    @Column(name = "widget_type", nullable = false, length = 20)
    private WidgetType widgetType;

    @Column(name = "is_enabled", nullable = false) // 홈에 표시 여부 (마이페이지 "구독 위젯 N개"의 기준)
    private boolean enabled = true;

    @Column(name = "is_pinned", nullable = false) // 핀 고정 여부
    private boolean pinned = false;

    // @Column(name = "pinned_content_id") // 위젯 안 소식 고정 (보류 기능, 지금은 안 씀)
    // private Long pinnedContentId;

    @Column(name = "lane", nullable = false) // 홈 보드 몇 번째 열 (0·1·2). SMALLINT라서 Short
    private Short lane = 0;

    @Column(name = "sort_order", nullable = false) // 같은 열 안 순서. SMALLINT라서 Short
    private Short sortOrder = 0;

    @LastModifiedDate // 바뀔 때마다 현재 시각 자동 저장
    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;
}
