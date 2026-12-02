package com.safesiren.backend.agent.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.report.service.DailyBlockReader;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** 에이전트 브리핑 서비스 테스트 (DB 없이 가짜 Repository, 블록 JSON 은 직접 작성) */
@ExtendWith(MockitoExtension.class)
class AgentBriefingServiceTest {

    private static final LocalDate DATE = LocalDate.of(2026, 11, 18);
    private static final String SIREN_URL = "https://portal.kosha.or.kr/download";

    /** 11/18 데이터를 줄인 것: 블록 4개 + 관계없는 블록 1개 */
    private static final String BODY = """
            [
              {"kind":"BRIEFING_ITEM","evidence_id":"x"},
              {"kind":"HOME_SUMMARY","version":2,"target_date":"2026-11-17","total":13,
               "digest":{"kind":"insight","text":"오늘의 인사이트"}},
              {"kind":"AGENT_CASES","version":1,"target_date":"2026-11-17","source_date":"2026-11-17",
               "groups":[{"accident_type":"질식","cases":[{"siren_id":"798c7715-2ef5-5469-9f86-451be32e8571",
                 "report":{"title":"울산 저장탱크 배출 중 질식","gaps":["내부 메모"]},
                 "evidence":{"siren:798c7715-2ef5-5469-9f86-451be32e8571":{"kind":"siren","source_url":"%s"}}}]}]},
              {"kind":"AGENT_OVERVIEW","version":1,"as_of":"2026-11-18",
               "data":{"basis":{"year":2026,"quarter":3}},"analysis":{"flow":[]}},
              {"kind":"AGENT_WEATHER","version":1,"as_of":"2026-11-18","season":["cold"],"upcoming":null,"today":null,"hazards":[]}
            ]
            """.formatted(SIREN_URL);

    @Mock
    private ReportRepository reportRepository;

    private AgentBriefingService service;

    @BeforeEach
    void setUp() {
        service = new AgentBriefingService(reportRepository, new DailyBlockReader(new ObjectMapper()));
    }

    @Test
    void DAILY_행이_없으면_preparing_과_블록_null() {
        given(reportRepository.findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, DATE))
                .willReturn(Optional.empty());

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.date()).isEqualTo(DATE);
        assertThat(res.status()).isEqualTo("preparing");
        assertThat(res.home()).isNull();
        assertThat(res.cases()).isNull();
        assertThat(res.overview()).isNull();
        assertThat(res.weather()).isNull();
    }

    @Test
    void 블록_4개를_그대로_담는다() {
        givenDaily(BODY);

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.status()).isEqualTo("ready");
        assertThat(res.home().path("digest").path("text").asText()).isEqualTo("오늘의 인사이트");
        assertThat(res.weather().path("season").get(0).asText()).isEqualTo("cold");

        // 가공 없음: 내부 메모·통계 숫자·사이렌 원문 링크가 그대로, 백엔드가 덧붙인 필드도 없음
        JsonNode c = res.cases().path("groups").get(0).path("cases").get(0);
        assertThat(c.path("report").has("gaps")).isTrue();
        assertThat(c.has("content_id")).isFalse();
        assertThat(c.path("evidence").path("siren:798c7715-2ef5-5469-9f86-451be32e8571").path("source_url").asText())
                .isEqualTo(SIREN_URL);
        assertThat(res.overview().path("data").path("basis").path("year").asInt()).isEqualTo(2026);
    }

    @Test
    void 사고_그림_illustration_도_그대로_null_도_그대로() {
        givenDaily("""
                [{"kind":"AGENT_CASES","version":1,"target_date":"2026-11-17","source_date":"2026-11-17",
                  "groups":[{"accident_type":"떨어짐","cases":[
                    {"siren_id":"a","illustration_code":"scaffold",
                     "illustration":{"code":"scaffold","name":"비계 발판 떨어짐",
                                     "url":"https://example.com/illustrations/scaffold-v1.webp","matched_by":"cause_object"}},
                    {"siren_id":"b","illustration_code":"ladder","illustration":null}]}]}]
                """);

        AgentBriefingResponse res = service.getBriefing(DATE);

        JsonNode cases = res.cases().path("groups").get(0).path("cases");
        JsonNode withPicture = cases.get(0).path("illustration");
        assertThat(withPicture.path("code").asText()).isEqualTo("scaffold");
        assertThat(withPicture.path("name").asText()).isEqualTo("비계 발판 떨어짐");
        assertThat(withPicture.path("url").asText()).isEqualTo("https://example.com/illustrations/scaffold-v1.webp");
        assertThat(withPicture.path("matched_by").asText()).isEqualTo("cause_object");
        assertThat(cases.get(0).path("illustration_code").asText()).isEqualTo("scaffold"); // 배치용 필드도 그대로

        // 그림 주소가 아직 없으면 null 그대로 (키가 빠지지 않음 → 프론트가 그림 자리 숨김)
        assertThat(cases.get(1).has("illustration")).isTrue();
        assertThat(cases.get(1).path("illustration").isNull()).isTrue();
    }
    
    @Test
    void 버전이_다르거나_없는_블록은_null() {
        givenDaily("""
                [
                  {"kind":"HOME_SUMMARY","version":1,"total":13},
                  {"kind":"AGENT_OVERVIEW","version":1,"as_of":"2026-11-18","analysis":{}}
                ]
                """);

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.status()).isEqualTo("ready");
        assertThat(res.home()).isNull(); // 지원 버전은 2
        assertThat(res.cases()).isNull(); // 블록 없음 → 사고 없는 날 화면
        assertThat(res.overview()).isNotNull();
        assertThat(res.weather()).isNull();
    }

    @Test
    void JSON_이_깨져_있으면_블록_null_이고_500_아님() {
        givenDaily("[{\"kind\":");

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.status()).isEqualTo("ready");
        assertThat(res.home()).isNull();
        assertThat(res.cases()).isNull();
        assertThat(res.overview()).isNull();
        assertThat(res.weather()).isNull();
    }

    @Test
    void date_가_없으면_오늘_KST() {
        LocalDate today = LocalDate.now(ZoneId.of("Asia/Seoul"));
        given(reportRepository.findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, today))
                .willReturn(Optional.empty());

        AgentBriefingResponse res = service.getBriefing(null);

        assertThat(res.date()).isEqualTo(today);
        verify(reportRepository).findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, today);
    }

    // ===== 도우미 =====

    /** 그날 DAILY 리포트가 있고 body_paragraphs 가 body 인 상황 */
    private void givenDaily(String body) {
        Report report = mock(Report.class);
        given(report.getBodyParagraphs()).willReturn(body);
        given(reportRepository.findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, DATE))
                .willReturn(Optional.of(report));
    }
}