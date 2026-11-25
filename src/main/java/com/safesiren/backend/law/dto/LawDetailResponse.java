package com.safesiren.backend.law.dto;

import com.safesiren.backend.content.dto.DomainItem;
import com.safesiren.backend.law.entity.LegalPublicationItem;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

/** CONTENT-04 입법예고·법령 제·개정 상세 응답 (kind 로 모양이 나뉨) */
public sealed interface LawDetailResponse permits LawDetailResponse.Notice, LawDetailResponse.Publication {

    /** ① 입법·행정예고 (kind = "NOTICE") */
    record Notice(
            Long contentId,
            String kind, // "NOTICE"
            String title, // content.title
            String analysis, // content.analysis (⚠️ 현재 LAW 전체 0건 → 항상 null, AI 담당이 채울 예정)
            OffsetDateTime contentDate, // content.content_date
            String noticeKind, // 예고 종류
            String noticeNumber, // 공고 번호
            LocalDate announcedOn, // 공고일
            LocalDate opinionStartDate, // 의견 제출 시작일 (⚠️ 현재 0/100건)
            LocalDate opinionEndDate, // 의견 제출 마감일
            String submissionUrl, // 의견 제출 주소 (legal_notices.opinion_submission_url)
            String purpose, // 개정 이유 (⚠️ 현재 66/100건만 있음)
            String majorChanges, // 주요 내용 (⚠️ 현재 65/100건만 있음)
            List<String> targets, // 대상 법령 (⚠️ 현재 100건 모두 [])
            String sourceStatus, // 원문 상태 (⚠️ 현재 100건 모두 빈 값 → null)
            String sourceUrl, // 원문 보기 링크 (첫 원문)
            List<DomainItem> domains // 담당 분야 (⚠️ 현재 LAW 전체 0건 → [], AI 담당이 채울 예정)
    ) implements LawDetailResponse {
    }

    /** ② 공포된 법령 제·개정 (kind = "PUBLICATION") */
    record Publication(
            Long contentId,
            String kind, // "PUBLICATION"
            String title,
            String analysis,
            OffsetDateTime contentDate,
            List<PublicationItem> items, // 항목 목록 (item_order 순)
            String sourceUrl,
            List<DomainItem> domains) implements LawDetailResponse {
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