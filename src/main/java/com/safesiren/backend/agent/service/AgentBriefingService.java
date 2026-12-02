package com.safesiren.backend.agent.service;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.safesiren.backend.agent.dto.AgentBriefingResponse;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.report.service.DailyBlockKind;
import com.safesiren.backend.report.service.DailyBlockReader;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.EnumSet;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 에이전트 브리핑 조회: AI 일일 배치가 그날 DAILY 리포트(body_paragraphs)에 넣어 둔 블록 4개를 그대로 내려 줌
 * - AI 요청: 블록 값은 가공하지 않음 (표시 규칙은 프론트, AI 명세 09 문서 6절)
 * - 다른 날짜 블록으로 대신 채우지 않음 (이전 결과 재사용은 배치가 이미 함)
 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AgentBriefingService {

    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final Set<DailyBlockKind> KINDS = EnumSet.allOf(DailyBlockKind.class); // 4종 전부

    private final ReportRepository reportRepository;
    private final DailyBlockReader dailyBlockReader;

    /** date 가 null 이면 오늘(KST) */
    public AgentBriefingResponse getBriefing(LocalDate date) {
        LocalDate target = (date != null) ? date : LocalDate.now(SEOUL);

        // 1. 그날 DAILY 행이 없으면 배치 전
        Optional<Report> report = reportRepository
                .findByReportTypeAndReportDateAndDomainCodeIsNull(ReportType.DAILY, target);
        if (report.isEmpty()) {
            return new AgentBriefingResponse(target, AgentBriefingResponse.PREPARING, null, null, null, null);
        }

        // 2. 블록 고르기 (없거나 버전이 다르면 그 블록은 null, JSON 이 깨져도 500 대신 null)
        Map<DailyBlockKind, ObjectNode> blocks = dailyBlockReader.read(report.get().getBodyParagraphs(), target, KINDS);

        // 3. 그대로 담기
        return new AgentBriefingResponse(
                target,
                AgentBriefingResponse.READY,
                blocks.get(DailyBlockKind.HOME_SUMMARY),
                blocks.get(DailyBlockKind.AGENT_CASES),
                blocks.get(DailyBlockKind.AGENT_OVERVIEW),
                blocks.get(DailyBlockKind.AGENT_WEATHER));
    }
}