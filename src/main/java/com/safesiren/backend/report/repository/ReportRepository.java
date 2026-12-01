package com.safesiren.backend.report.repository;

import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

/** 리포트 조회 (MAIL-02 본문은 findById) */
public interface ReportRepository extends JpaRepository<Report, Long> {

    /** 에이전트 브리핑: 그날 전사(DAILY, 분야 없음) 리포트 1건. 유니크 인덱스 uq_report_common_date 로 날짜당 1행 */
    Optional<Report> findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType reportType, LocalDate reportDate);
}
