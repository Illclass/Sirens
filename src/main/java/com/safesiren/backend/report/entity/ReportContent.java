package com.safesiren.backend.report.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 리포트에 포함된 소식 (조회 전용)
 * REPORT-02 "함께 볼 최근 소식" 에 필요한 컬럼만 매핑 (근거용 chunk·quote·page 등은 제외)
 * report·content 는 연관관계 없이 ID 값만 (ContentDomain 과 같은 방식)
 */
@Entity
@Table(name = "report_content")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED) // JPA 용 기본 생성자, 외부에서 new 금지
public class ReportContent {

    @Id
    @Column(name = "report_content_id")
    private Long id;

    @Column(name = "report_id", nullable = false)
    private Long reportId; // 어느 리포트에 속하는지

    @Column(name = "content_id", nullable = false)
    private Long contentId; // 포함된 소식 번호

    @Column(name = "sort_order", nullable = false)
    private Short sortOrder; // 표시 순서 (0부터). DB 가 SMALLINT 라서 Short (Integer 면 validate 실패)
}