package com.safesiren.backend.stats.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.report.service.DailyBlockReader;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.WeatherItem;
import java.time.LocalDate;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** 재해 통계 화면 AI 요약·날씨 테스트 (DB 없이 가짜 Repository, 블록 JSON 은 직접 작성) */
@ExtendWith(MockitoExtension.class)
class StatsAiWeatherReaderTest {

    private static final LocalDate DATE = LocalDate.of(2026, 12, 1);

    /** 통계 기준 2026년 3분기, 발행 분기 2026-Q4 */
    private static final String OVERVIEW = """
            {"kind":"AGENT_OVERVIEW","version":1,"quarter":"2026-Q4","as_of":"2026-12-01",
             "data":{"basis":{"year":2026,"quarter":3,"kind":"provisional"}},
             "analysis":{
               "flow":[{"text":"올해 사고사망은 줄었습니다.","evidence_ids":["flow"]}],
               "notable":[{"category":"화재·폭발·파열","text":"사망이 26명에서 38명으로 늘었습니다.","evidence_ids":[]}],
               "prepare":[{"text":"다가오는 분기 대비","evidence_ids":[]}],
               "outlook":[]}}
            """;

    private static final String WEATHER_SEASON = """
            {"kind":"AGENT_WEATHER","version":1,"as_of":"2026-12-01",
             "season":["heavy_snow","cold"],"upcoming":null,
             "hazards":[
               {"code":"heavy_snow","name":"대설","risks":["창고 지붕 무너짐","지붕 위 제설 중 떨어짐"]},
               {"code":"cold","name":"한파","risks":["결빙된 통로 미끄러짐"]},
               {"code":"heat","name":"폭염","risks":["열사병"]}]}
            """;

    private static final String WEATHER_UPCOMING = """
            {"kind":"AGENT_WEATHER","version":1,"as_of":"2026-10-15",
             "season":[],"upcoming":{"month":11,"codes":["dry_fire"]},
             "hazards":[{"code":"dry_fire","name":"건조기 화재","risks":["난방기 주변 화재"]}]}
            """;

    private static final String WEATHER_NONE = """
            {"kind":"AGENT_WEATHER","version":1,"as_of":"2026-10-15","season":[],"upcoming":null,"hazards":[]}
            """;

    @Mock
    private ReportRepository reportRepository;

    private StatsAiWeatherReader reader;

    @BeforeEach
    void setUp() {
        reader = new StatsAiWeatherReader(reportRepository, new DailyBlockReader(new ObjectMapper()));
    }

    @Test
    void DAILY_행이_없으면_둘_다_null() {
        given(reportRepository.findFirstByReportTypeAndDomainCodeIsNullOrderByReportDateDesc(ReportType.DAILY))
                .willReturn(Optional.empty());

        assertThat(reader.read(2026, 3)).isEqualTo(StatsAiWeatherReader.Result.EMPTY);
    }

    @Test
    void 통계_기준_분기와_같으면_ai_를_채운다() {
        givenLatest("[" + OVERVIEW + "]");

        StatsAiWeatherReader.Result result = reader.read(2026, 3);

        assertThat(result.ai().year()).isEqualTo(2026);
        assertThat(result.ai().quarter()).isEqualTo(3);
        assertThat(result.ai().flow()).containsExactly("올해 사고사망은 줄었습니다.");
        assertThat(result.ai().notable()).hasSize(1);
        assertThat(result.ai().notable().get(0).category()).isEqualTo("화재·폭발·파열");
        assertThat(result.ai().notable().get(0).text()).isEqualTo("사망이 26명에서 38명으로 늘었습니다.");
    }

    @Test
    void 분기가_다르면_ai_는_null_날씨는_그대로() {
        givenLatest("[" + OVERVIEW + "," + WEATHER_SEASON + "]");

        StatsAiWeatherReader.Result result = reader.read(2026, 2); // 지난 분기 선택

        assertThat(result.ai()).isNull();
        assertThat(result.weather()).isNotNull();
    }

    @Test
    void 이달_계절_항목으로_날씨_카드() {
        givenLatest("[" + WEATHER_SEASON + "]");

        StatsAiWeatherReader.Result result = reader.read(2026, 3);

        assertThat(result.weather().month()).isEqualTo(12); // as_of 의 달
        assertThat(result.weather().items()).containsExactly( // season 순서, 폭염(season 아님)은 빠짐
                new WeatherItem("heavy_snow", "대설", "창고 지붕 무너짐"),
                new WeatherItem("cold", "한파", "결빙된 통로 미끄러짐"));
    }

    @Test
    void 계절_항목이_없으면_upcoming_으로() {
        givenLatest("[" + WEATHER_UPCOMING + "]");

        StatsAiWeatherReader.Result result = reader.read(2026, 3);

        assertThat(result.weather().month()).isEqualTo(11); // upcoming.month
        assertThat(result.weather().items()).containsExactly(
                new WeatherItem("dry_fire", "건조기 화재", "난방기 주변 화재"));
    }

    @Test
    void 계절도_upcoming_도_없으면_날씨_null() {
        givenLatest("[" + WEATHER_NONE + "]");

        assertThat(reader.read(2026, 3).weather()).isNull();
    }

    @Test
    void risks_첫_값이_JSON_null_이면_risk_도_null() {
        givenLatest("""
                [{"kind":"AGENT_WEATHER","version":1,"as_of":"2026-12-01","season":["cold"],"upcoming":null,
                  "hazards":[{"code":"cold","name":"한파","risks":[null]}]}]
                """);

        StatsAiWeatherReader.Result result = reader.read(2026, 3);

        assertThat(result.weather().items()).containsExactly(new WeatherItem("cold", "한파", null)); // "null" 글자가 아님
    }

    @Test
    void 블록이_없으면_둘_다_null() {
        givenLatest("[]");

        assertThat(reader.read(2026, 3)).isEqualTo(StatsAiWeatherReader.Result.EMPTY);
    }

    @Test
    void 읽다가_오류가_나도_둘_다_null() {
        given(reportRepository.findFirstByReportTypeAndDomainCodeIsNullOrderByReportDateDesc(ReportType.DAILY))
                .willThrow(new RuntimeException("DB 오류"));

        assertThat(reader.read(2026, 3)).isEqualTo(StatsAiWeatherReader.Result.EMPTY);
    }

    // ===== 도우미 =====

    /** 가장 최근 DAILY 리포트의 body_paragraphs 가 body 인 상황 */
    private void givenLatest(String body) {
        Report report = mock(Report.class);
        given(report.getBodyParagraphs()).willReturn(body);
        given(report.getReportDate()).willReturn(DATE);
        given(reportRepository.findFirstByReportTypeAndDomainCodeIsNullOrderByReportDateDesc(ReportType.DAILY))
                .willReturn(Optional.of(report));
    }
}