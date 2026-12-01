package com.safesiren.backend.report.repository;

import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

/** 리포트 조회 (MAIL-02 본문은 findById) */
public interface ReportRepository extends JpaRepository<Report, Long> {

    /** 가장 최근 전사(DAILY, 분야 없음) 리포트 1건. 재해 통계 화면의 AI 요약·날씨가 읽음 */
    Optional<Report> findFirstByReportTypeAndDomainCodeIsNullOrderByReportDateDesc(ReportType reportType);
}
