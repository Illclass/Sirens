package com.safesiren.backend.report.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.report.dto.ReportBlock;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * report.body_paragraphs (JSON 문자열) → 블록 목록
 * 저장 형식이 아직 확정되지 않아서, 어떤 모양이 와도 예외 없이 읽을 수 있는 것만 읽음
 * - 형식이 틀린 블록은 건너뛰고 [REPORT_BODY] 경고 로그를 남김 (화면이 비는 원인을 로그로 확인)
 * - 형식이 확정되면 이 클래스만 고치면 됨
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class ReportBodyParser {

    private final ObjectMapper objectMapper; // Spring Boot 기본 JSON 도구

    /** 본문 JSON 을 블록 목록으로 (읽을 수 없으면 빈 목록) */
    public List<ReportBlock> parse(Long reportId, String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }

        // 1. JSON 읽기 (깨진 JSON 이면 본문 없음으로 처리)
        JsonNode root;
        try {
            root = objectMapper.readTree(json);
        } catch (JsonProcessingException e) {
            log.warn("[REPORT_BODY] reportId={} JSON 을 읽을 수 없음", reportId);
            return List.of();
        }
        if (!root.isArray()) { // DB 제약상 배열이지만 혹시 몰라서
            log.warn("[REPORT_BODY] reportId={} 배열이 아님", reportId);
            return List.of();
        }

        // 2. 블록 하나씩 읽기 (틀린 것만 건너뜀)
        List<ReportBlock> blocks = new ArrayList<>();
        int index = 0;
        for (JsonNode node : root) {
            if (!node.isObject()) { // 예: ["문단1", "문단2"]
                log.warn("[REPORT_BODY] reportId={} [{}] 객체가 아니라 건너뜀", reportId, index);
            } else {
                String kind = text(node, "kind");
                if (kind == null) {
                    log.warn("[REPORT_BODY] reportId={} [{}] kind 가 없어 건너뜀", reportId, index);
                } else {
                    blocks.add(new ReportBlock(
                            kind.trim().toUpperCase(Locale.ROOT), // "section" → "SECTION"
                            text(node, "text"),
                            text(node, "title"),
                            text(node, "body"),
                            longValue(node, "imageContentId"),
                            text(node, "caption")));
                }
            }
            index++;
        }
        return blocks;
    }

    /** 글자 칸: 없거나 글자가 아니거나 비어 있으면 null */
    private static String text(JsonNode node, String field) {
        JsonNode value = node.get(field);
        if (value == null || !value.isTextual()) {
            return null;
        }
        String text = value.asText();
        return text.isBlank() ? null : text;
    }

    /** 숫자 칸: 9 또는 "9" 는 9, 그 밖(없음, "abc", 9.5)은 null */
    private static Long longValue(JsonNode node, String field) {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (value.isIntegralNumber() && value.canConvertToLong()) { // 정수 숫자
            return value.asLong();
        }
        if (value.isTextual()) { // 숫자 모양의 글자
            try {
                return Long.parseLong(value.asText().trim());
            } catch (NumberFormatException e) {
                return null;
            }
        }
        return null;
    }
}