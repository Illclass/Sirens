package com.safesiren.backend.moel.service;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.dto.DomainItem;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentAttachmentRepository;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.repository.ContentDomainRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.moel.dto.MoelNoticeDetailResponse;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class MoelNoticeService {

    private final ContentDocumentRepository contentDocumentRepository;
    private final ContentAttachmentRepository contentAttachmentRepository;
    private final ContentDomainRepository contentDomainRepository;
    private final S3UrlService s3UrlService;

    /** CONTENT-05 고용노동부 소식 상세 */
    public MoelNoticeDetailResponse getMoelNotice(Long contentId) {
        // 1. 소식 + 원문 조회 (없거나 MOEL 이 아니면 빈 목록 → 404)
        List<ContentSourceRow> rows = contentDocumentRepository.findWithDocuments(contentId, ContentType.MOEL);
        if (rows.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
        ContentSourceRow row = rows.get(0); // 첫 번째 원문 (document_id 가 가장 작은 것)

        // 2. 첨부파일: 우리 S3 사본이 있으면 presigned URL(10분), 없으면 원래 주소
        List<AttachmentItem> attachments = contentAttachmentRepository.findAttachments(contentId)
                .stream()
                .map(da -> {
                    String url = s3UrlService.presignGet(da.getStorageKey()); // key 가 null 이면 null
                    return AttachmentItem.of(da, url != null ? url : da.getSourceUrl());
                })
                .toList();

        // 3. 담당 분야 (PRIMARY 먼저)
        List<DomainItem> domains = contentDomainRepository
                .findByContentIdOrderByDomainRoleAscDomainCodeAsc(contentId)
                .stream()
                .map(DomainItem::from)
                .toList();

        return new MoelNoticeDetailResponse(
                row.contentId(),
                row.title(),
                row.analysis(),
                blankToNull(row.departmentName()),
                row.contentDate(),
                blankToNull(row.bodyText()),
                blankToNull(row.summary()),
                row.sourceUrl(),
                attachments,
                domains);
    }

    /** "" 이나 공백뿐인 값은 null 로 (프론트는 null 만 확인하면 됨) */
    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }
}