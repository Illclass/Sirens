package com.safesiren.backend.report.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.LocalDate;
import java.util.EnumMap;
import java.util.Map;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * DAILY 리포트 body_paragraphs(JSON 배열)에서 AI 배치 블록을 kind·version 으로 골라 줌
 * - 읽기만 함 (DB 값은 바꾸지 않음)
 * - JSON 이 깨져 있어도 예외 대신 빈 결과 → 화면 전체가 500 으로 깨지지 않게
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DailyBlockReader {

    private final ObjectMapper objectMapper;

    /**
     * @param bodyParagraphs report.body_paragraphs 원문
     * @param reportDate     로그용 리포트 날짜
     * @param kinds          꺼낼 블록 종류
     * @return 종류별 블록 (없거나 버전이 다르면 그 종류는 빠짐)
     */
    public Map<DailyBlockKind, ObjectNode> read(String bodyParagraphs, LocalDate reportDate, Set<DailyBlockKind> kinds) {
        Map<DailyBlockKind, ObjectNode> blocks = new EnumMap<>(DailyBlockKind.class);
        if (bodyParagraphs == null || bodyParagraphs.isBlank()) {
            return blocks;
        }
        JsonNode root;
        try {
            root = objectMapper.readTree(bodyParagraphs);
        } catch (JsonProcessingException e) {
            log.error("[DAILY_BLOCK] {} body_paragraphs JSON 을 읽지 못함", reportDate, e);
            return blocks;
        }
        if (!root.isArray()) {
            log.warn("[DAILY_BLOCK] {} body_paragraphs 가 배열이 아님", reportDate);
            return blocks;
        }
        for (JsonNode node : root) {
            if (!(node instanceof ObjectNode block)) {
                continue;
            }
            String kind = block.path("kind").asText("");
            for (DailyBlockKind k : kinds) {
                if (!k.name().equals(kind)) {
                    continue;
                }
                int version = block.path("version").asInt(-1);
                if (k.version() == version) {
                    blocks.putIfAbsent(k, block); // 같은 종류가 여러 개면 첫 번째
                } else {
                    log.warn("[DAILY_BLOCK] {} {} 버전 {} 는 지원하지 않음 (지원: {})", reportDate, kind, version, k.version());
                }
            }
        }
        return blocks;
    }
}