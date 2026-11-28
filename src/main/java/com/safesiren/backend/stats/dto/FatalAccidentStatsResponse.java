package com.safesiren.backend.stats.dto;

import java.util.List;

/**
 * STATS-01 중대재해 사망사고 통계 응답 (고용노동부 잠정 통계)
 * - 모든 숫자는 그해 1월 ~ 분기 말까지 누적, prev 는 전년 같은 기간
 */
public record FatalAccidentStatsResponse(
        int year, // 조회한 연도
        int quarter, // 누적 분기 (3 = 1~9월)
        List<Period> availablePeriods, // 선택할 수 있는 기간 (전년 비교 데이터가 있는 것만, 최근 연도 먼저)
        Summary summary, // 사망사고 건수·사망자 수
        Breakdowns breakdowns) { // 분포 6종

    /** 선택 가능한 기간: 연도별 분기 목록 */
    public record Period(int year, List<Integer> quarters) {
    }

    /** 요약 숫자 (올해 vs 전년 같은 기간) */
    public record Summary(
            int accidentCount, int prevAccidentCount, // 사망사고 건수
            int fatalityCount, int prevFatalityCount) { // 사망자 수
    }

    /** 분포 6종 (각 목록에 합계 행은 빠짐, 항목 코드 순) */
    public record Breakdowns(
            List<Item> industry, // 업종
            List<Item> accidentType, // 재해 유형
            List<Item> region, // 지역(시도)
            List<Item> sizeManufacturing, // 규모: 제조업 근로자수
            List<Item> sizeConstruction, // 규모: 건설업 공사금액
            List<Item> sizeOther) { // 규모: 기타 업종 근로자수
    }

    /** 분포 한 줄 (발생 건수 기준) */
    public record Item(
            String code, // 항목 코드
            String name, // 항목 이름
            int count, // 올해 사망사고 건수
            int prevCount) { // 전년 같은 기간 건수 (전년에 없던 항목이면 0)
    }
}
