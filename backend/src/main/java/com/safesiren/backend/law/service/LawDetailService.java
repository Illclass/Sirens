package com.safesiren.backend.law.service;

import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.service.AttachmentReader;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.law.dto.LawDetailResponse;
import com.safesiren.backend.law.dto.LawDetailResponse.Instruction;
import com.safesiren.backend.law.dto.LawDetailResponse.Notice;
import com.safesiren.backend.law.dto.LawDetailResponse.Publication;
import com.safesiren.backend.law.dto.LawDetailResponse.PublicationItem;
import com.safesiren.backend.law.entity.LegalNotice;
import com.safesiren.backend.law.entity.LegalPublicationItem;
import com.safesiren.backend.law.repository.LegalNoticeRepository;
import com.safesiren.backend.law.repository.LegalPublicationItemRepository;
import com.safesiren.backend.source.dto.InstructionSourceMeta;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.util.List;
import java.util.Optional;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class LawDetailService {

    private final ContentDocumentRepository contentDocumentRepository;
    private final LegalNoticeRepository legalNoticeRepository;
    private final LegalPublicationItemRepository legalPublicationItemRepository;
    private final SourceDocumentRepository sourceDocumentRepository;
    private final AttachmentReader attachmentReader;

    /**
     * CONTENT-04 법령 상세
     * kind 판단 순서: NOTICE → PUBLICATION → INSTRUCTION → 셋 다 아니면 404
     */
    public LawDetailResponse getLaw(Long contentId) {
        // 1. 소식 + 원문 (없거나 LAW 가 아니면 404)
        List<ContentSourceRow> rows = contentDocumentRepository.findWithDocuments(contentId, ContentType.LAW);
        if (rows.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
        ContentSourceRow row = rows.get(0); // 첫 번째 원문 (document_id 가 가장 작은 것)

        // 2. legal_notices 에 있으면 NOTICE
        Optional<LegalNotice> notice = legalNoticeRepository.findById(contentId);
        if (notice.isPresent()) {
            return toNotice(row, notice.get());
        }

        // 3. legal_publication_items 에 있으면 PUBLICATION
        List<LegalPublicationItem> items = legalPublicationItemRepository.findByContentIdOrderByItemOrderAsc(contentId);
        if (!items.isEmpty()) {
            return toPublication(row, items);
        }

        // 4. 첫 원문이 훈령·예규·고시(law_instruction)면 INSTRUCTION (원문이 없으면 건너뜀)
        if (row.documentId() != null) {
            Optional<InstructionSourceMeta> meta = sourceDocumentRepository.findInstructionMeta(row.documentId());
            if (meta.isPresent()) {
                return toInstruction(row, meta.get());
            }
        }

        // 5. 셋 다 아니면 404 (예: 목록에서 빠진 법령 원문)
        throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
    }

    /** 입법·행정예고 응답 */
    private Notice toNotice(ContentSourceRow row, LegalNotice n) {
        return new Notice(
                row.contentId(),
                "NOTICE",
                row.title(),
                row.analysis(),
                row.contentDate(),
                n.getAnnouncedOn(),
                n.getOpinionStartDate(),
                n.getOpinionEndDate(),
                blankToNull(n.getPurpose()),
                blankToNull(n.getMajorChanges()),
                row.sourceUrl());
    }

    /** 공포된 제·개정 응답 */
    private Publication toPublication(ContentSourceRow row, List<LegalPublicationItem> items) {
        return new Publication(
                row.contentId(),
                "PUBLICATION",
                row.title(),
                row.analysis(),
                row.contentDate(),
                items.stream().map(PublicationItem::from).toList(),
                row.sourceUrl());
    }

    /** 훈령·예규·고시 응답 (담당부서·본문·원문 주소는 첫 원문, 첨부는 공통 컴포넌트) */
    private Instruction toInstruction(ContentSourceRow row, InstructionSourceMeta meta) {
        return new Instruction(
                row.contentId(),
                "INSTRUCTION",
                row.title(),
                row.analysis(),
                row.contentDate(),
                blankToNull(meta.getSourceCategory()),
                blankToNull(meta.getRuleNumber()),
                blankToNull(row.departmentName()),
                blankToNull(row.bodyText()),
                attachmentReader.read(row.contentId()),
                row.sourceUrl());
    }

    /** "" 이나 공백뿐인 값은 null 로 (프론트는 null 만 확인하면 됨) */
    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }
}