package com.safesiren.backend.report.repository;

import com.safesiren.backend.report.dto.ReportDay;
import com.safesiren.backend.report.entity.Report;
import java.time.LocalDate;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ReportRepository extends JpaRepository<Report, Long> {

    /** REPORT-01: 내 분야 리포트(CUSTOM) 달력 — 날짜 오름차순 */
    @Query("""
            select new com.safesiren.backend.report.dto.ReportDay(r.reportDate, r.id)
            from Report r
            where r.reportType = com.safesiren.backend.report.entity.ReportType.CUSTOM
              and r.domainCode = :domainCode
              and r.reportDate between :start and :end
            order by r.reportDate
            """)
    List<ReportDay> findCustomDays(@Param("domainCode") String domainCode,
            @Param("start") LocalDate start,
            @Param("end") LocalDate end);
}