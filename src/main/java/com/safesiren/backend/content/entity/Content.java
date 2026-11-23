package com.safesiren.backend.content.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 소식 (사이렌·뉴스·입법예고·고용노동부 공통) — content 테이블 한 줄
 * 수집·AI 쪽이 채우는 데이터라 백엔드는 읽기만 한다. (그래서 번호 자동 생성·setter 없음)
 * route_code, is_assignment_reviewed, created_at 은 백엔드에서 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "content")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Content {

    @Id
    @Column(name = "content_id")
    private Long id;

    @Enumerated(EnumType.STRING) // DB의 'SIREN' 같은 글자 ↔ ContentType.SIREN
    @Column(name = "content_type", nullable = false, length = 50)
    private ContentType contentType;

    @Column(name = "title", nullable = false, length = 500) // 목록·상세 공통 제목
    private String title;

    @Column(name = "preview", length = 200) // 본문 첫 줄 미리보기 (없을 수 있음)
    private String preview;

    @Column(name = "analysis", columnDefinition = "TEXT") // 상세 "분석한 핵심" (AI 작성, 없으면 null)
    private String analysis;

    @Column(name = "content_date", nullable = false) // 게시 일시 — 목록 정렬 기준
    private OffsetDateTime contentDate;

}
