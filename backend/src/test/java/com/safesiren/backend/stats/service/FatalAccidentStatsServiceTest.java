package com.safesiren.backend.stats.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;

import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Ai;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.Weather;
import com.safesiren.backend.stats.dto.FatalAccidentStatsResponse.WeatherItem;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository.StatRow;
import com.safesiren.backend.stats.repository.FatalAccidentStatsRepository.YearQuarter;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** STATS-01 서비스 테스트: AI 요약·날씨가 응답에 실리는지 (DB 없이 가짜 Repository) */
@ExtendWith(MockitoExtension.class)
class FatalAccidentStatsServiceTest {

    private static final YearQuarter Q3_2026 = new YearQuarter(2026, 3);
    private static final YearQuarter Q3_2025 = new YearQuarter(2025, 3);

    @Mock
    private FatalAccidentStatsRepository statsRepository;

    @Mock
    private StatsAiWeatherReader statsAiWeatherReader;

    @InjectMocks
    private FatalAccidentStatsService service;

    @Test
    void 실제_조회_기간으로_AI요약_날씨를_읽어_응답에_싣는다() {
        givenStats();
        Ai ai = new Ai(2026, 3, List.of("올해 흐름"), List.of());
        Weather weather = new Weather(12, List.of(new WeatherItem("cold", "한파", "결빙된 통로 미끄러짐")));
        given(statsAiWeatherReader.read(2026, 3)).willReturn(new StatsAiWeatherReader.Result(ai, weather));

        FatalAccidentStatsResponse res = service.getFatalAccidents(null, null); // 생략 → 최근 기간

        assertThat(res.year()).isEqualTo(2026);
        assertThat(res.quarter()).isEqualTo(3);
        assertThat(res.ai()).isEqualTo(ai);
        assertThat(res.weather()).isEqualTo(weather);
        assertThat(res.summary().accidentCount()).isEqualTo(342); // 기존 숫자 그대로
        assertThat(res.summary().prevAccidentCount()).isEqualTo(440);
    }

    @Test
    void 블록이_없으면_ai_weather_는_null() {
        givenStats();
        given(statsAiWeatherReader.read(2026, 3)).willReturn(StatsAiWeatherReader.Result.EMPTY);

        FatalAccidentStatsResponse res = service.getFatalAccidents(null, null);

        assertThat(res.ai()).isNull();
        assertThat(res.weather()).isNull();
    }

    // ===== 도우미 =====

    /** 2025·2026년 3분기 데이터가 있음 (2026년 3분기만 전년 비교 가능) */
    private void givenStats() {
        given(statsRepository.findPeriods()).willReturn(List.of(Q3_2025, Q3_2026));
        given(statsRepository.findByPeriod(Q3_2026)).willReturn(List.of(total(342, 366)));
        given(statsRepository.findByPeriod(Q3_2025)).willReturn(List.of(total(440, 457)));
    }

    /** 재해 유형(전체) 합계 행 */
    private static StatRow total(int accidents, int fatalities) {
        return new StatRow("accident_type", "all", "00", "합계", true, accidents, fatalities);
    }
}