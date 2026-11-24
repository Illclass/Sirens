package com.safesiren.backend.law.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDate;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 공포된 법령 제·개정 항목 (content 1개 → 항목 여러 개). 수집 쪽이 채우고 백엔드는 조회만 한다.
 * ⚠️ 2026-11 기준 실데이터 0건 (가짜 데이터로만 검증). 수집 쪽이 채우면 코드 수정 없이 PUBLICATION 응답이 나옴
 * publication_kind, law_key, notice_content_id, notice_target_key, legal_type,
 * publication_number 는 명세에 없어서 매핑하지 않음
 */
@Entity
@Table(name = "legal_publication_items")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LegalPublicationItem {

    @Id
    @Column(name = "publication_item_id")
    private Long id;

    @Column(name = "content_id", nullable = false)
    private Long contentId; // 소식 번호

    @Column(name = "item_order", nullable = false)
    private Short itemOrder; // 소식 안에서의 순서 (DB 가 SMALLINT 라 Short)

    @Column(name = "target_name", nullable = false, columnDefinition = "TEXT")
    private String targetName; // 대상 법령 이름

    @Column(name = "issuing_organization", length = 200)
    private String issuingOrganization; // 법령별 발행기관

    @Column(name = "promulgation_date")
    private LocalDate promulgationDate; // 공포일

    @Column(name = "effective_date")
    private LocalDate effectiveDate; // 시행일

    @Column(name = "amendment_type", length = 50)
    private String amendmentType; // 개정 종류 (예: '조항신설')

    @Column(name = "major_changes", columnDefinition = "TEXT")
    private String majorChanges; // 주요 내용

    @Column(name = "before_text", columnDefinition = "TEXT")
    private String beforeText; // 개정 전 조문

    @Column(name = "after_text", columnDefinition = "TEXT")
    private String afterText; // 개정 후 조문
}