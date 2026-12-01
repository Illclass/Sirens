package com.safesiren.backend.stats.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Breakdowns;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Item;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Period;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Summary;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository.StatRow;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository.YearQuarter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** STATS-01 중대재해 사망사고 통계 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class FatalAccidentStatsService {

    private final FatalAccidentStatsRepository statsRepository;
    private final StatsAiWeatherReader statsAiWeatherReader; // ✦ AI 요약·날씨 (배치 블록)

    /**
     * @param year    연도 (없으면 가장 최근 기간, 이때 quarter 는 무시)
     * @param quarter 누적 분기 1~4 (year 만 있으면 그해 가장 최근 분기)
     */
    public FatalAccidentStatsResponse getFatalAccidents(Integer year, Integer quarter) {
        // 1. 선택 가능한 기간 = 전년 같은 분기 데이터가 있는 기간 (전년 대비 비교를 해야 해서)
        List<YearQuarter> all = statsRepository.findPeriods(); // 오래된 순
        Set<YearQuarter> exists = Set.copyOf(all);
        List<YearQuarter> available = all.stream()
                .filter(p -> exists.contains(p.previousYear()))
                .toList();
        if (available.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND); // 통계 데이터가 아직 없음
        }

        // 2. 조회할 기간 고르기 (없는 기간이면 404)
        YearQuarter target = resolveTarget(available, year, quarter);

        // 3. 올해·전년 행 조회 → "dimension/scope" 별로 묶기
        Map<String, List<StatRow>> current = groupByScope(statsRepository.findByPeriod(target));
        Map<String, List<StatRow>> previous = groupByScope(statsRepository.findByPeriod(target.previousYear()));

        // 4. 요약: 재해 유형(전체)의 합계 행 사용 (어느 분포의 합계든 숫자는 같음)
        StatRow total = totalRow(current);
        StatRow prevTotal = totalRow(previous);
        Summary summary = new Summary(
                total.accidentCount(), prevTotal.accidentCount(),
                total.fatalityCount(), prevTotal.fatalityCount());

        // 5. 분포 6종 (화면 탭 ↔ DB 기준)
        Breakdowns breakdowns = new Breakdowns(
                items(current, previous, "industry/accident_industry"),
                items(current, previous, "accident_type/all"),
                items(current, previous, "region/province"),
                items(current, previous, "size/manufacturing_employee_count"),
                items(current, previous, "size/construction_contract_amount"),
                items(current, previous, "size/other_employee_count"));

        // 6. ✦ AI 요약·날씨별 현장 위험 (가장 최근 DAILY 블록, 없으면 null)
        StatsAiWeatherReader.Result aiWeather = statsAiWeatherReader.read(target.year(), target.quarter());

        return new FatalAccidentStatsResponse(
                target.year(), target.quarter(), toPeriods(available), summary, breakdowns,
                aiWeather.ai(), aiWeather.weather());
    }

    /** 요청한 연도·분기 → 실제 조회 기간 */
    private YearQuarter resolveTarget(List<YearQuarter> available, Integer year, Integer quarter) {
        if (year == null) {
            return available.get(available.size() - 1); // 가장 최근 기간
        }
        return available.stream()
                .filter(p -> p.year() == year)
                .filter(p -> quarter == null || p.quarter() == quarter)
                .max(Comparator.comparingInt(YearQuarter::quarter)) // 분기를 안 주면 그해 마지막 분기
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));
    }

    /** 행들을 "dimension/scope" 키로 묶기 */
    private Map<String, List<StatRow>> groupByScope(List<StatRow> rows) {
        return rows.stream().collect(Collectors.groupingBy(r -> r.dimension() + "/" + r.scope()));
    }

    /** 재해 유형(전체)의 합계 행 (없으면 데이터 이상 → 404) */
    private StatRow totalRow(Map<String, List<StatRow>> rows) {
        return rows.getOrDefault("accident_type/all", List.of()).stream()
                .filter(StatRow::total)
                .findFirst()
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));
    }

    /** 분포 한 종류: 합계 행 빼고, 같은 항목 코드의 전년 건수를 붙임 */
    private List<Item> items(Map<String, List<StatRow>> current, Map<String, List<StatRow>> previous, String key) {
        Map<String, Integer> prevCountByCode = previous.getOrDefault(key, List.of()).stream()
                .collect(Collectors.toMap(StatRow::code, StatRow::accidentCount));
        return current.getOrDefault(key, List.of()).stream()
                .filter(r -> !r.total())
                .map(r -> new Item(r.code(), r.name(), r.accidentCount(), prevCountByCode.getOrDefault(r.code(), 0)))
                .toList(); // 쿼리가 항목 코드 순으로 정렬해 둠
    }

    /** 기간 목록 → 연도별 분기 목록 (최근 연도 먼저) */
    private List<Period> toPeriods(List<YearQuarter> available) {
        Map<Integer, List<Integer>> byYear = new TreeMap<>(Comparator.reverseOrder());
        for (YearQuarter p : available) {
            byYear.computeIfAbsent(p.year(), y -> new ArrayList<>()).add(p.quarter());
        }
        return byYear.entrySet().stream()
                .map(e -> new Period(e.getKey(), e.getValue()))
                .toList();
    }
}
