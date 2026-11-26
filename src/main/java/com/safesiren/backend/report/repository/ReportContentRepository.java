package com.safesiren.backend.report.repository;

import com.safesiren.backend.report.dto.ReportItem;
import com.safesiren.backend.report.entity.ReportContent;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ReportContentRepository extends JpaRepository<ReportContent, Long> {

    /** REPORT-02: 리포트에 포함된 소식 — sort_order 순 (없으면 빈 목록) */
    @Query("""
            select new com.safesiren.backend.report.dto.ReportItem(rc.sortOrder, c.id, c.contentType, c.title)
            from ReportContent rc
            join Content c on c.id = rc.contentId
            where rc.reportId = :reportId
            order by rc.sortOrder
            """)
    List<ReportItem> findItems(@Param("reportId") Long reportId);
}