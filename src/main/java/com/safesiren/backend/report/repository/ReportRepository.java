package com.safesiren.backend.report.repository;

import com.safesiren.backend.report.entity.Report;
import org.springframework.data.jpa.repository.JpaRepository;

/** 리포트 조회 (MAIL-02 본문은 findById) */
public interface ReportRepository extends JpaRepository<Report, Long> {
}