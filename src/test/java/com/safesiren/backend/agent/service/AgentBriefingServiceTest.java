package com.safesiren.backend.agent.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.siren.repository.SirenRepository;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** 에이전트 브리핑 서비스 테스트 (DB 없이 가짜 Repository, 블록 JSON 은 직접 작성) */
@ExtendWith(MockitoExtension.class)
class AgentBriefingServiceTest {

    private static final LocalDate DATE = LocalDate.of(2026, 11, 18);
    private static final String SIREN = "798c7715-2ef5-5469-9f86-451be32e8571";

    /** 11/18 시안 데이터를 줄인 것: 블록 3개 + 관계없는 블록 1개 */
    private static final String BODY = """
            [
              {"kind":"BRIEFING_ITEM","evidence_id":"x"},
              {"kind":"HOME_SUMMARY","version":2,"target_date":"2026-11-17","total":13,
               "issues":[{"rank":1,"source":{"siren_id":"%1$s","content_id":2673,"source_url":"https://portal.kosha.or.kr/download"}}]},
              {"kind":"AGENT_CASES","version":1,"target_date":"2026-11-17","source_date":"2026-11-17",
               "groups":[{"accident_type":"질식","cases":[{"siren_id":"%1$s",
                 "report":{"title":"울산 저장탱크 배출 중 질식","checklist":[{"text":"측정","evidence_ids":["law:1"]}],"gaps":["내부 메모"]},
                 "evidence":{
                   "siren:%1$s":{"evidence_id":"siren:%1$s","kind":"siren","source_url":"https://portal.kosha.or.kr/download"},
                   "siren:%1$s:prevention":{"evidence_id":"siren:%1$s:prevention","kind":"siren_prevention","source_url":"https://portal.kosha.or.kr/download"},
                   "law:1":{"evidence_id":"law:1","kind":"law_article","source_url":"https://www.law.go.kr/1"}}}]}]},
              {"kind":"AGENT_OVERVIEW","version":1,"as_of":"2026-11-18","quarter":"2026-Q4","fingerprint":"5b36",
               "data":{"big":true},"analysis":{"flow":[]},"evidence":{},"targets":[],"gaps":[],"dropped":[]}
            ]
            """.formatted(SIREN);

    @Mock
    private ReportRepository reportRepository;

    @Mock
    private SirenRepository sirenRepository;

    private AgentBriefingService service;

    @BeforeEach
    void setUp() {
        service = new AgentBriefingService(reportRepository, sirenRepository, new ObjectMapper());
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
        verifyNoInteractions(sirenRepository);
    }

    @Test
    void 블록_3개를_골라_ready_로_반환() {
        givenDaily(BODY);
        givenSirenContentId();

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.status()).isEqualTo("ready");
        assertThat(res.home().path("total").asInt()).isEqualTo(13);
        assertThat(res.cases().path("source_date").asText()).isEqualTo("2026-11-17");
        assertThat(res.overview().path("quarter").asText()).isEqualTo("2026-Q4");
    }

    @Test
    void 내부용_필드는_뺀다_gaps_data_fingerprint() {
        givenDaily(BODY);
        givenSirenContentId();

        AgentBriefingResponse res = service.getBriefing(DATE);

        JsonNode report = firstCase(res).path("report");
        assertThat(report.has("gaps")).isFalse();
        assertThat(report.path("checklist")).hasSize(1); // 다른 필드는 그대로
        assertThat(res.overview().has("data")).isFalse();
        assertThat(res.overview().has("fingerprint")).isFalse();
        assertThat(res.overview().has("targets")).isFalse();
        assertThat(res.overview().has("analysis")).isTrue();
    }

    @Test
    void 사이렌_근거는_다운로드_링크_대신_content_id() {
        givenDaily(BODY);
        givenSirenContentId();

        AgentBriefingResponse res = service.getBriefing(DATE);

        JsonNode c = firstCase(res);
        assertThat(c.path("content_id").asLong()).isEqualTo(2673L); // 사고에도 번호 추가

        JsonNode evidence = c.path("evidence");
        JsonNode siren = evidence.path("siren:" + SIREN);
        assertThat(siren.path("source_url").isNull()).isTrue();
        assertThat(siren.path("content_id").asLong()).isEqualTo(2673L);
        assertThat(evidence.path("siren:" + SIREN + ":prevention").path("source_url").isNull()).isTrue();

        // 법령 근거 링크는 그대로
        assertThat(evidence.path("law:1").path("source_url").asText()).isEqualTo("https://www.law.go.kr/1");

        // 홈 요약 사이렌 출처도 링크 제거, 번호는 유지
        JsonNode source = res.home().path("issues").get(0).path("source");
        assertThat(source.path("source_url").isNull()).isTrue();
        assertThat(source.path("content_id").asLong()).isEqualTo(2673L);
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
        assertThat(res.cases()).isNull(); // 블록 없음
        assertThat(res.overview()).isNotNull();
        verifyNoInteractions(sirenRepository); // 사이렌이 없으면 쿼리 안 함
    }

    @Test
    void JSON_이_깨져_있으면_블록_null_이고_500_아님() {
        givenDaily("[{\"kind\":");

        AgentBriefingResponse res = service.getBriefing(DATE);

        assertThat(res.status()).isEqualTo("ready");
        assertThat(res.home()).isNull();
        assertThat(res.cases()).isNull();
        assertThat(res.overview()).isNull();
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

    /** 사이렌 SIREN 은 2673번 소식 */
    private void givenSirenContentId() {
        given(sirenRepository.findContentIdsBySirenIds(anyCollection()))
                .willReturn(List.of(new Row(UUID.fromString(SIREN), 2673L)));
    }

    private static JsonNode firstCase(AgentBriefingResponse res) {
        return res.cases().path("groups").get(0).path("cases").get(0);
    }

    /** SirenContentIdRow 가짜 구현 (쿼리 결과 흉내) */
    private record Row(UUID getSirenId, Long getContentId) implements SirenRepository.SirenContentIdRow {
    }
}