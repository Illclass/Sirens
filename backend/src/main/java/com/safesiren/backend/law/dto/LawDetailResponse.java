package com.safesiren.backend.law.dto;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.law.entity.LegalPublicationItem;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

/** CONTENT-04 법령 상세 응답 (kind 로 모양이 나뉨: NOTICE / PUBLICATION / INSTRUCTION) */
public sealed interface LawDetailResponse
        permits LawDetailResponse.Notice, LawDetailResponse.Publication, LawDetailResponse.Instruction {

    /** ① 입법·행정예고 (kind = "NOTICE", legal_notices) */
    record Notice(
            Long contentId,
            String kind, // "NOTICE"
            String title,
            String analysis, // 없으면 null
            OffsetDateTime contentDate,
            LocalDate announcedOn, // 공고일
            LocalDate opinionStartDate, // 의견 제출 시작일
            LocalDate opinionEndDate, // 의견 제출 마감일
            String purpose, // 개정 이유
            String majorChanges, // 주요 내용
            String sourceUrl // 원문 보기 (첫 원문)
    ) implements LawDetailResponse {
    }

    /** ② 공포된 법령 제·개정 (kind = "PUBLICATION", legal_publication_items) */
    record Publication(
            Long contentId,
            String kind, // "PUBLICATION"
            String title,
            String analysis,
            OffsetDateTime contentDate,
            List<PublicationItem> items, // item_order 순
            String sourceUrl) implements LawDetailResponse {
    }

    /** ③ 훈령·예규·고시 (kind = "INSTRUCTION", 원문 종류 law_instruction) */
    record Instruction(
            Long contentId,
            String kind, // "INSTRUCTION"
            String title,
            String analysis,
            OffsetDateTime contentDate,
            String instructionType, // 고시 / 훈령 / 예규
            String ruleNumber, // 발령번호, 없으면 null
            String departmentName, // 담당부서
            String bodyText, // 원문 본문 (지금은 짧은 안내 문구)
            List<AttachmentItem> attachments, // 없으면 []
            String sourceUrl) implements LawDetailResponse {
    }

    /** 공포 항목 한 줄 */
    record PublicationItem(
            String amendmentType, // 개정 종류
            String targetName, // 대상 법령 이름
            LocalDate promulgationDate, // 공포일
            LocalDate effectiveDate, // 시행일
            String issuingOrganization, // 법령별 발행기관
            String majorChanges, // 주요 내용
            String beforeText, // 개정 전 조문 (없으면 null)
            String afterText // 개정 후 조문
    ) {
        public static PublicationItem from(LegalPublicationItem item) {
            return new PublicationItem(
                    item.getAmendmentType(),
                    item.getTargetName(),
                    item.getPromulgationDate(),
                    item.getEffectiveDate(),
                    item.getIssuingOrganization(),
                    item.getMajorChanges(),
                    item.getBeforeText(),
                    item.getAfterText());
        }
    }
}