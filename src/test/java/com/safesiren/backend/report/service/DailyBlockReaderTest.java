package com.safesiren.backend.report.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.LocalDate;
import java.util.EnumSet;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

/** DAILY 블록 고르기 테스트 (진짜 ObjectMapper 로 JSON 읽기) */
class DailyBlockReaderTest {

    private static final LocalDate DATE = LocalDate.of(2026, 12, 1);
    private static final Set<DailyBlockKind> OVERVIEW_WEATHER =
            EnumSet.of(DailyBlockKind.AGENT_OVERVIEW, DailyBlockKind.AGENT_WEATHER);

    private final DailyBlockReader reader = new DailyBlockReader(new ObjectMapper());

    @Test
    void 요청한_종류와_버전만_고른다() {
        String body = """
                [
                  {"kind":"BRIEFING_ITEM","evidence_id":"x"},
                  {"kind":"AGENT_CASES","version":1,"groups":[]},
                  {"kind":"AGENT_OVERVIEW","version":1,"as_of":"2026-12-01"},
                  {"kind":"AGENT_WEATHER","version":1,"as_of":"2026-12-01"}
                ]
                """;

        Map<DailyBlockKind, ObjectNode> blocks = reader.read(body, DATE, OVERVIEW_WEATHER);

        assertThat(blocks).containsOnlyKeys(DailyBlockKind.AGENT_OVERVIEW, DailyBlockKind.AGENT_WEATHER);
        assertThat(blocks.get(DailyBlockKind.AGENT_OVERVIEW).path("as_of").asText()).isEqualTo("2026-12-01");
    }

    @Test
    void 버전이_다르면_버린다() {
        String body = """
                [ {"kind":"HOME_SUMMARY","version":1,"total":13} ]
                """;

        Map<DailyBlockKind, ObjectNode> blocks = reader.read(body, DATE, EnumSet.of(DailyBlockKind.HOME_SUMMARY));

        assertThat(blocks).isEmpty();
    }

    @Test
    void JSON이_깨지면_빈_결과() {
        assertThat(reader.read("[{\"kind\":", DATE, OVERVIEW_WEATHER)).isEmpty();
    }

    @Test
    void 배열이_아니면_빈_결과() {
        assertThat(reader.read("{}", DATE, OVERVIEW_WEATHER)).isEmpty();
    }

    @Test
    void 비어_있으면_빈_결과() {
        assertThat(reader.read(null, DATE, OVERVIEW_WEATHER)).isEmpty();
        assertThat(reader.read("", DATE, OVERVIEW_WEATHER)).isEmpty();
    }
}