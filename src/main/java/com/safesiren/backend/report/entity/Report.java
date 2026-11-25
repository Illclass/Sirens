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

/**
 * AI 가 만든 리포트 (조회 전용)
 * - DAILY: 전체 리포트 (domain_code = null, 날짜당 1건)
 * - CUSTOM: 분야별 리포트 (domain_code = 'M1'~'M7', 날짜·분야당 1건)
 * REPORT-01 달력에 필요한 컬럼만 매핑. 제목·본문·PDF 는 REPORT-02 에서 추가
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
}