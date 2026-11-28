package com.safesiren.backend.stats.repository;

import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * 중대재해 사망사고 통계 조회 (moel_fatal_accident_statistics)
 * - 수집 쪽이 채우는 읽기 전용 테이블이라 엔티티 없이 SQL 로 바로 조회
 * - 잠정 통계(provisional)만 사용: 분기마다 있고, 전년과 같은 기준으로 비교할 수 있음
 *   (확정 통계 final 은 4분기에만 있어서 섞으면 전년 비교 기준이 달라짐)
 * - 기간은 항상 그해 1월 1일 ~ 분기 말일 누적 → period_end 로 연도·분기를 구함
 */
@Repository
@RequiredArgsConstructor
public class FatalAccidentStatsRepository {

    private final NamedParameterJdbcTemplate jdbc;

    /** DB 에 있는 기간 목록 (연도·분기, 오래된 순) */
    public List<YearQuarter> findPeriods() {
        return jdbc.query("""
                select distinct
                       cast(extract(year from period_end) as integer)      as year,
                       cast(extract(month from period_end) as integer) / 3 as quarter
                from moel_fatal_accident_statistics
                where statistics_kind = 'provisional'
                order by year, quarter
                """,
                (rs, i) -> new YearQuarter(rs.getInt("year"), rs.getInt("quarter")));
    }

    /** 한 기간의 전체 행: 분포 6종 + 각 분포의 합계 행 (항목 코드 순) */
    public List<StatRow> findByPeriod(YearQuarter period) {
        return jdbc.query("""
                select dimension, scope, category_code, category_name, is_total,
                       accident_count, fatality_count
                from moel_fatal_accident_statistics
                where statistics_kind = 'provisional'
                  and extract(year from period_end) = :year
                  and extract(month from period_end) = :month
                order by dimension, scope, category_code
                """,
                Map.of("year", period.year(), "month", period.quarter() * 3),
                (rs, i) -> new StatRow(
                        rs.getString("dimension"),
                        rs.getString("scope"),
                        rs.getString("category_code"),
                        rs.getString("category_name"),
                        rs.getBoolean("is_total"),
                        rs.getInt("accident_count"),
                        rs.getInt("fatality_count")));
    }

    /** 연도 + 누적 분기 (3 = 1~9월) */
    public record YearQuarter(int year, int quarter) {

        /** 전년 같은 분기 */
        public YearQuarter previousYear() {
            return new YearQuarter(year - 1, quarter);
        }
    }

    /** 통계 한 줄 */
    public record StatRow(
            String dimension, // industry / accident_type / region / size
            String scope, // 세부 기준 (예: size 는 제조업 근로자수·건설업 공사금액 등)
            String code, // 항목 코드 ('00' 은 합계)
            String name, // 항목 이름 (예: 떨어짐)
            boolean total, // 합계 행 여부
            int accidentCount, // 사망사고 건수
            int fatalityCount) { // 사망자 수
    }
}
