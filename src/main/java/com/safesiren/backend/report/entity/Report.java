package com.safesiren.backend.report.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDate;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * AI 가 만든 리포트 (조회 전용)
 * - DAILY: 전체 리포트 (domain_code = null, 날짜당 1건)
 * - CUSTOM: 분야별 리포트 (domain_code = 'M1'~'M7', 날짜·분야당 1건)
 * REPORT-01 달력: id·종류·날짜·분야 / REPORT-02 상세: + 제목·요약·헤드라인·본문·PDF 키
 */
@Entity
@Table(name = "report")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED) // JPA 용 기본 생성자, 외부에서 new 금지
public class Report {

    @Id
    @Column(name = "report_id")
    private Long id;

    @Enumerated(EnumType.STRING) // DB 에 'DAILY' / 'CUSTOM' 문자열로 저장되어 있음
    @Column(name = "report_type", nullable = false, length = 20)
    private ReportType reportType;

    @Column(name = "report_date", nullable = false)
    private LocalDate reportDate; // 달력에 찍히는 날짜

    @Column(name = "domain_code", length = 20)
    private String domainCode; // DAILY 는 null, CUSTOM 은 'M1'~'M7'

    @Column(name = "title", nullable = false, length = 300)
    private String title; // 날짜 요약 제목

    @Column(name = "summary", columnDefinition = "TEXT")
    private String summary; // 날짜 요약 설명 (없을 수 있음)

    @Column(name = "headline", length = 500)
    private String headline; // 스키마에만 있음. 리포트를 PDF 로 보여 주게 되어 지금은 응답에 쓰지 않음

    /**
     * 본문 블록 JSON (스키마에만 있음). 리포트를 PDF 로 보여 주게 되어 지금은 읽지 않음
     * 문자열 그대로 받아서, 어떤 값이 들어 있어도 엔티티 조회에서 실패하지 않음
     */
    @JdbcTypeCode(SqlTypes.JSON) // DB 타입 jsonb ↔ 자바 String
    @Column(name = "body_paragraphs", nullable = false)
    private String bodyParagraphs;

    @Column(name = "pdf_key", columnDefinition = "TEXT")
    private String pdfKey; // S3 키 (예: 'reports/2026-11-16-M5.pdf'). 아직 못 만들었으면 null
}