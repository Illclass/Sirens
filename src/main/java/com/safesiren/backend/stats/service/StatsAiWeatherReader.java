package com.safesiren.backend.stats.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.report.service.DailyBlockKind;
import com.safesiren.backend.report.service.DailyBlockReader;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Ai;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Notable;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Weather;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.WeatherItem;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * 재해 통계 화면(#stats)의 "✦ AI 요약"·"날씨별 현장 위험"
 * - 가장 최근 DAILY 리포트의 AGENT_OVERVIEW·AGENT_WEATHER 블록에서 필요한 값만 고름 (AI 명세 6.5절)
 * - 블록이 없거나 읽다가 문제가 생겨도 null 로 넘김 (기존 통계 숫자는 그대로 나가야 함)
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class StatsAiWeatherReader {

    private static final Set<DailyBlockKind> KINDS = EnumSet.of(DailyBlockKind.AGENT_OVERVIEW, DailyBlockKind.AGENT_WEATHER);

    private final ReportRepository reportRepository;
    private final DailyBlockReader dailyBlockReader;

    /** ai·weather 한 묶음 (없으면 각각 null) */
    public record Result(Ai ai, Weather weather) {
        public static final Result EMPTY = new Result(null, null);
    }

    /**
     * @param year    화면에서 조회한 연도 (실제 조회 기간)
     * @param quarter 화면에서 조회한 누적 분기
     */
    public Result read(int year, int quarter) {
        try {
            Optional<Report> latest = reportRepository
                    .findFirstByReportTypeAndDomainCodeIsNullOrderByReportDateDesc(ReportType.DAILY);
            if (latest.isEmpty()) {
                return Result.EMPTY;
            }
            Report report = latest.get();
            Map<DailyBlockKind, ObjectNode> blocks =
                    dailyBlockReader.read(report.getBodyParagraphs(), report.getReportDate(), KINDS);
            return new Result(
                    toAi(blocks.get(DailyBlockKind.AGENT_OVERVIEW), year, quarter),
                    toWeather(blocks.get(DailyBlockKind.AGENT_WEATHER)));
        } catch (RuntimeException e) {
            log.error("[STATS] AI 요약·날씨 블록을 읽지 못함", e);
            return Result.EMPTY;
        }
    }

    /** 통계 기준 분기(data.basis)가 고른 기간과 같을 때만 flow·notable 문장 */
    Ai toAi(ObjectNode overview, int year, int quarter) {
        if (overview == null) {
            return null;
        }
        JsonNode basis = overview.path("data").path("basis");
        if (basis.path("year").asInt(-1) != year || basis.path("quarter").asInt(-1) != quarter) {
            return null; // 지난 분기를 고르면 프론트가 코드 문장(✦ 없이)을 씀
        }
        JsonNode analysis = overview.path("analysis");
        List<String> flow = new ArrayList<>();
        for (JsonNode sentence : analysis.path("flow")) {
            String text = sentence.path("text").asText("");
            if (!text.isBlank()) {
                flow.add(text);
            }
        }
        List<Notable> notable = new ArrayList<>();
        for (JsonNode sentence : analysis.path("notable")) {
            String text = sentence.path("text").asText("");
            if (!text.isBlank()) {
                notable.add(new Notable(sentence.path("category").asText(null), text));
            }
        }
        if (flow.isEmpty() && notable.isEmpty()) {
            return null;
        }
        return new Ai(year, quarter, flow, notable);
    }

    /** 이달 계절 항목(season), 없으면 다가오는 항목(upcoming)마다 이름과 주의할 사고 첫 줄 */
    Weather toWeather(ObjectNode weather) {
        if (weather == null) {
            return null;
        }
        List<String> codes = texts(weather.path("season"));
        Integer month = monthOf(weather.path("as_of").asText(null));
        if (codes.isEmpty()) {
            JsonNode upcoming = weather.path("upcoming"); // season 이 빌 때만 { month, codes }
            codes = texts(upcoming.path("codes"));
            int upcomingMonth = upcoming.path("month").asInt(0);
            month = (upcomingMonth >= 1 && upcomingMonth <= 12) ? upcomingMonth : null;
        }
        if (codes.isEmpty() || month == null) {
            return null; // 칸 숨김
        }
        Map<String, JsonNode> hazards = new HashMap<>();
        for (JsonNode hazard : weather.path("hazards")) {
            hazards.putIfAbsent(hazard.path("code").asText(""), hazard);
        }
        List<WeatherItem> items = new ArrayList<>();
        for (String code : codes) {
            JsonNode hazard = hazards.get(code);
            if (hazard == null) {
                continue; // 설명이 없는 항목은 건너뜀
            }
            JsonNode risks = hazard.path("risks");
            String risk = (risks.isArray() && !risks.isEmpty()) ? risks.get(0).asText(null) : null; // JSON null 이면 "null" 글자 대신 null
            items.add(new WeatherItem(code, hazard.path("name").asText(code), risk));
        }
        return items.isEmpty() ? null : new Weather(month, items);
    }

    /** 문자열 배열 → 빈 값 뺀 목록 */
    private static List<String> texts(JsonNode array) {
        List<String> list = new ArrayList<>();
        for (JsonNode node : array) {
            String text = node.asText("");
            if (!text.isBlank()) {
                list.add(text);
            }
        }
        return list;
    }

    /** "2026-12-01" → 12, 형식이 틀리면 null */
    private static Integer monthOf(String date) {
        if (date == null) {
            return null;
        }
        try {
            return LocalDate.parse(date).getMonthValue();
        } catch (DateTimeParseException e) {
            return null;
        }
    }
}