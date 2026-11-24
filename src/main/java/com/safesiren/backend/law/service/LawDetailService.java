package com.safesiren.backend.law.service;

import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.dto.DomainItem;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.repository.ContentDomainRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.law.dto.LawDetailResponse;
import com.safesiren.backend.law.dto.LawDetailResponse.Notice;
import com.safesiren.backend.law.dto.LawDetailResponse.Publication;
import com.safesiren.backend.law.dto.LawDetailResponse.PublicationItem;
import com.safesiren.backend.law.entity.LegalNotice;
import com.safesiren.backend.law.entity.LegalPublicationItem;
import com.safesiren.backend.law.repository.LegalNoticeRepository;
import com.safesiren.backend.law.repository.LegalPublicationItemRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class LawDetailService {

    private final ContentDocumentRepository contentDocumentRepository;
    private final ContentDomainRepository contentDomainRepository;
    private final LegalNoticeRepository legalNoticeRepository;
    private final LegalPublicationItemRepository legalPublicationItemRepository;

    /** CONTENT-04 입법예고·법령 제·개정 상세 */
    public LawDetailResponse getLaw(Long contentId) {
        // 1. 소식 + 원문 (없거나 LAW 가 아니면 404)
        List<ContentSourceRow> rows = contentDocumentRepository.findWithDocuments(contentId, ContentType.LAW);
        if (rows.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
        ContentSourceRow row = rows.get(0); // 첫 번째 원문 (document_id 가 가장 작은 것)

        // 2. legal_notices 에 있으면 NOTICE
        LegalNotice notice = legalNoticeRepository.findById(contentId).orElse(null);
        if (notice != null) {
            return toNotice(row, notice, findDomains(contentId));
        }

        // 3. 없고 legal_publication_items 에 있으면 PUBLICATION
        List<LegalPublicationItem> items = legalPublicationItemRepository.findByContentIdOrderByItemOrderAsc(contentId);
        if (!items.isEmpty()) {
            return toPublication(row, items, findDomains(contentId));
        }

        // 4. 둘 다 없으면 404 (명세 규칙)
        // ⚠️ 2026-11 기준 데이터 현황: LAW 1551건 중 legal_notices 100건만 있고
        // legal_publication_items 는 0건
        // → 최근 제·개정(MOEL_REVISION)·훈령·예규·고시(MOEL_INSTRUCTION)·법령 조문(LAW_GO_KR_STATUTES)
        // 약 1451건이 여기서 404. 코드 문제가 아니라 수집 데이터가 아직 없는 것 (수집 담당 확인 중)
        // 팀에서 "상세 없으면 공통 정보만 보여 주기"로 정하면 이 자리에 분기 추가
        throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
    }

    /** 입법·행정예고 응답 조립 */
    private Notice toNotice(ContentSourceRow row, LegalNotice n, List<DomainItem> domains) {
        return new Notice(
                row.contentId(),
                "NOTICE",
                row.title(),
                row.analysis(),
                row.contentDate(),
                n.getNoticeKind(),
                blankToNull(n.getNoticeNumber()),
                n.getAnnouncedOn(),
                n.getOpinionStartDate(),
                n.getOpinionEndDate(),
                blankToNull(n.getOpinionSubmissionUrl()),
                blankToNull(n.getPurpose()),
                blankToNull(n.getMajorChanges()),
                n.getTargets() == null ? List.of() : n.getTargets(),
                blankToNull(n.getSourceStatus()),
                row.sourceUrl(),
                domains);
    }

    /** 공포된 제·개정 응답 조립 */
    private Publication toPublication(ContentSourceRow row, List<LegalPublicationItem> items,
            List<DomainItem> domains) {
        return new Publication(
                row.contentId(),
                "PUBLICATION",
                row.title(),
                row.analysis(),
                row.contentDate(),
                items.stream().map(PublicationItem::from).toList(),
                row.sourceUrl(),
                domains);
    }

    /** 담당 분야 (PRIMARY 먼저) */
    private List<DomainItem> findDomains(Long contentId) {
        return contentDomainRepository.findByContentIdOrderByDomainRoleAscDomainCodeAsc(contentId)
                .stream()
                .map(DomainItem::from)
                .toList();
    }

    /** "" 이나 공백뿐인 값은 null 로 (프론트는 null 만 확인하면 됨) */
    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }
}