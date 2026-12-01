package com.safesiren.backend.agent.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.safesiren.backend.agent.dto.AgentBlockKind;
import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.siren.repository.SirenRepository;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 에이전트 브리핑 조회: AI 일일 배치가 DAILY 리포트(body_paragraphs)에 넣어 둔 블록을 읽어 전달만 함
 * (AI 호출·계산 없음, PDF 는 프론트가 만듦)
 */
@Slf4j
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AgentBriefingService {

    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final String SIREN_PREFIX = "siren:"; // 사이렌 근거 id: siren:{uuid} 또는 siren:{uuid}:prevention
    private static final int LARGE_CASES_BYTES = 500 * 1024; // 넘으면 목록·상세 분리 검토
    private static final List<String> OVERVIEW_FIELDS = List.of("as_of", "quarter", "analysis", "evidence");

    private final ReportRepository reportRepository;
    private final SirenRepository sirenRepository;
    private final ObjectMapper objectMapper;

    /** date 가 null 이면 오늘(KST) */
    public AgentBriefingResponse getBriefing(LocalDate date) {
        LocalDate target = (date != null) ? date : LocalDate.now(SEOUL);

        // 1. 그날 DAILY 행이 없으면 배치 전
        Optional<Report> report = reportRepository
                .findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, target);
        if (report.isEmpty()) {
            return new AgentBriefingResponse(target, AgentBriefingResponse.PREPARING, null, null, null);
        }

        // 2. 블록 고르기 (없거나 버전이 다르면 그 블록은 없음)
        Map<AgentBlockKind, ObjectNode> blocks = readBlocks(report.get().getBodyParagraphs(), target);
        ObjectNode home = blocks.get(AgentBlockKind.HOME_SUMMARY);
        ObjectNode cases = blocks.get(AgentBlockKind.AGENT_CASES);
        ObjectNode overview = blocks.get(AgentBlockKind.AGENT_OVERVIEW);

        // 3. 사이렌 UUID → 소식 번호 (쿼리 1번)
        Map<UUID, Long> contentIds = findContentIds(home, cases, overview);

        // 4. 정리: 내부용 필드 빼기, 사이렌 근거는 다운로드 링크 대신 앱 안 상세 번호
        if (home != null) {
            cleanHome(home, contentIds);
        }
        if (cases != null) {
            cleanCases(cases, contentIds);
            logCasesSize(cases, target);
        }
        ObjectNode cleanOverview = (overview != null) ? cleanOverview(overview, contentIds) : null;

        return new AgentBriefingResponse(target, AgentBriefingResponse.READY, home, cases, cleanOverview);
    }

    /** body_paragraphs(JSON 배열)에서 kind·version 이 맞는 블록만. JSON 이 깨져 있으면 빈 결과 (홈 전체가 500 나지 않게) */
    Map<AgentBlockKind, ObjectNode> readBlocks(String bodyParagraphs, LocalDate target) {
        Map<AgentBlockKind, ObjectNode> blocks = new EnumMap<>(AgentBlockKind.class);
        if (bodyParagraphs == null || bodyParagraphs.isBlank()) {
            return blocks;
        }
        JsonNode root;
        try {
            root = objectMapper.readTree(bodyParagraphs);
        } catch (JsonProcessingException e) {
            log.error("[AGENT] {} DAILY body_paragraphs JSON 을 읽지 못함", target, e);
            return blocks;
        }
        if (!root.isArray()) {
            log.warn("[AGENT] {} DAILY body_paragraphs 가 배열이 아님", target);
            return blocks;
        }
        for (JsonNode node : root) {
            if (!node.isObject()) {
                continue;
            }
            String kind = node.path("kind").asText("");
            int version = node.path("version").asInt(-1);
            for (AgentBlockKind k : AgentBlockKind.values()) {
                if (k.name().equals(kind)) {
                    if (k.version() == version) {
                        blocks.putIfAbsent(k, (ObjectNode) node); // 같은 종류가 여러 개면 첫 번째
                    } else {
                        log.warn("[AGENT] {} {} 버전 {} 는 지원하지 않음 (지원: {})", target, kind, version, k.version());
                    }
                }
            }
        }
        return blocks;
    }

    /** 블록 안의 사이렌 UUID 를 모아 소식 번호로 바꿈. 없으면 쿼리 안 함 */
    private Map<UUID, Long> findContentIds(ObjectNode home, ObjectNode cases, ObjectNode overview) {
        Set<UUID> ids = new HashSet<>();
        if (home != null) {
            for (JsonNode issue : home.path("issues")) {
                addUuid(ids, issue.path("source").path("siren_id").asText(null));
            }
        }
        if (cases != null) {
            for (JsonNode group : cases.path("groups")) {
                for (JsonNode c : group.path("cases")) {
                    addUuid(ids, c.path("siren_id").asText(null));
                    c.path("evidence").fieldNames().forEachRemaining(key -> addUuid(ids, sirenIdOf(key)));
                }
            }
        }
        if (overview != null) {
            overview.path("evidence").fieldNames().forEachRemaining(key -> addUuid(ids, sirenIdOf(key)));
        }
        if (ids.isEmpty()) {
            return Map.of();
        }
        Map<UUID, Long> map = new HashMap<>();
        for (SirenRepository.SirenContentIdRow row : sirenRepository.findContentIdsBySirenIds(ids)) {
            map.put(row.getSirenId(), row.getContentId());
        }
        return map;
    }

    /** 홈 요약: 사이렌 이슈 출처는 다운로드 링크를 빼고 content_id 로 */
    private void cleanHome(ObjectNode home, Map<UUID, Long> contentIds) {
        for (JsonNode issue : home.path("issues")) {
            JsonNode source = issue.path("source");
            if (source instanceof ObjectNode s && s.hasNonNull("siren_id")) {
                s.putNull("source_url");
                if (!s.hasNonNull("content_id")) {
                    putContentId(s, toUuid(s.path("siren_id").asText(null)), contentIds);
                }
            }
        }
    }

    /** 사고 묶음: 사고마다 content_id 추가, report.gaps 제거, 사이렌 근거 링크 바꾸기 */
    private void cleanCases(ObjectNode cases, Map<UUID, Long> contentIds) {
        for (JsonNode group : cases.path("groups")) {
            for (JsonNode node : group.path("cases")) {
                if (!(node instanceof ObjectNode c)) {
                    continue;
                }
                putContentId(c, toUuid(c.path("siren_id").asText(null)), contentIds);
                if (c.get("report") instanceof ObjectNode report) {
                    report.remove("gaps"); // 내부 검토용
                }
                if (c.get("evidence") instanceof ObjectNode evidence) {
                    applySirenLinks(evidence, contentIds);
                }
            }
        }
    }

    /** 통계 개요: 화면에 쓰는 필드만 (data 약 170KB, fingerprint·targets·gaps·dropped 제외) */
    private ObjectNode cleanOverview(ObjectNode overview, Map<UUID, Long> contentIds) {
        ObjectNode clean = objectMapper.createObjectNode();
        for (String field : OVERVIEW_FIELDS) {
            if (overview.has(field)) {
                clean.set(field, overview.get(field));
            }
        }
        if (clean.get("evidence") instanceof ObjectNode evidence) {
            applySirenLinks(evidence, contentIds);
        }
        return clean;
    }

    /** 근거 중 사이렌(siren:{uuid}…)은 source_url → null, content_id 추가 (나중에 링크 정책이 바뀌면 여기만 고침) */
    private void applySirenLinks(ObjectNode evidence, Map<UUID, Long> contentIds) {
        Iterator<Map.Entry<String, JsonNode>> it = evidence.fields();
        while (it.hasNext()) {
            Map.Entry<String, JsonNode> entry = it.next();
            if (!(entry.getValue() instanceof ObjectNode ev)) {
                continue;
            }
            String evidenceId = ev.path("evidence_id").asText(entry.getKey());
            UUID sirenId = toUuid(sirenIdOf(evidenceId));
            if (sirenId != null) {
                ev.putNull("source_url");
                putContentId(ev, sirenId, contentIds);
            }
        }
    }

    private void logCasesSize(ObjectNode cases, LocalDate target) {
        try {
            int bytes = objectMapper.writeValueAsBytes(cases).length;
            if (bytes > LARGE_CASES_BYTES) {
                log.warn("[AGENT] {} 사고 묶음 {}KB: 목록·상세 분리 검토", target, bytes / 1024);
            } else {
                log.info("[AGENT] {} 사고 묶음 {}KB", target, bytes / 1024);
            }
        } catch (JsonProcessingException e) {
            log.debug("[AGENT] 크기 계산 실패", e);
        }
    }

    /** "siren:{uuid}" 또는 "siren:{uuid}:prevention" → "{uuid}", 사이렌 근거가 아니면 null */
    private static String sirenIdOf(String evidenceId) {
        if (evidenceId == null || !evidenceId.startsWith(SIREN_PREFIX)) {
            return null;
        }
        return evidenceId.split(":")[1];
    }

    private static void putContentId(ObjectNode node, UUID sirenId, Map<UUID, Long> contentIds) {
        Long contentId = (sirenId == null) ? null : contentIds.get(sirenId);
        if (contentId != null) {
            node.put("content_id", contentId);
        } else {
            node.putNull("content_id"); // DB 에 없는 사이렌 → 프론트는 상세 링크 숨김
        }
    }

    private static void addUuid(Set<UUID> ids, String text) {
        UUID id = toUuid(text);
        if (id != null) {
            ids.add(id);
        }
    }

    private static UUID toUuid(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        try {
            return UUID.fromString(text);
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}