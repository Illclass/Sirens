package com.safesiren.backend.law.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDate;
import java.util.List;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * 입법·행정예고 상세 (content 1개당 1행). 수집 쪽이 채우고 백엔드는 조회만 한다.
 * opinion_submission_email, opinion_submission_address 는 명세에 없어서 매핑하지 않음
 */
@Entity
@Table(name = "legal_notices")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LegalNotice {

    @Id
    @Column(name = "content_id")
    private Long contentId; // 소식 번호 (PK 이자 content 참조)

    @Column(name = "notice_kind", nullable = false, length = 50)
    private String noticeKind; // 예고 종류 (예: '입법', '행정')

    @Column(name = "notice_number", length = 100)
    private String noticeNumber; // 공고 번호

    @Column(name = "announced_on")
    private LocalDate announcedOn; // 공고일

    @Column(name = "opinion_start_date")
    private LocalDate opinionStartDate; // 의견 제출 시작일

    @Column(name = "opinion_end_date")
    private LocalDate opinionEndDate; // 의견 제출 마감일

    @Column(name = "opinion_submission_url", columnDefinition = "TEXT")
    private String opinionSubmissionUrl; // 의견 제출 주소

    @Column(name = "purpose", columnDefinition = "TEXT")
    private String purpose; // 개정 이유

    @Column(name = "major_changes", columnDefinition = "TEXT")
    private String majorChanges; // 주요 내용

    @Column(name = "source_status", length = 50)
    private String sourceStatus; // 원문 상태 (예: '진행중')

    @JdbcTypeCode(SqlTypes.JSON) // ["산업안전보건법 시행령"] ↔ List.of("산업안전보건법 시행령")
    @Column(name = "targets", nullable = false, columnDefinition = "jsonb")
    private List<String> targets; // 대상 법령 이름 목록
}