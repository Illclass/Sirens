package com.safesiren.backend.news.service;

import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.dto.DomainItem;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.repository.ContentDomainRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.news.dto.NewsDetailResponse;
import com.safesiren.backend.source.dto.NewsSourceMeta;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * CONTENT-03 뉴스 상세
 * ⚠️ 2026-11 기준 데이터 현황: NEWS 소식 0건, 뉴스 수집 경로(source_feed) 미등록
 * → 지금은 어떤 번호든 404. 가짜 데이터로만 검증함 (공공누리 / 일반 언론사 / 원문 없음)
 * ⚠️ 수집 쪽에서 채워야 정상 표시되는 값
 * - source_document.metadata 의 "license" (예: "KOGL-1") → 없으면 전문 대신 요약만 나감
 * - source_feed.organization 은 한글 이름 (예: "대한민국 정책브리핑") → 출처 문구에 그대로 들어감
 * - source_document.department_name 에 언론사 이름
 */

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class NewsService {

    /** 전문을 보여 줘도 되는 공공누리 유형 (제1유형: 출처 표시만 하면 자유 이용) */
    private static final String PUBLIC_LICENSE = "KOGL-1";

    private final ContentDocumentRepository contentDocumentRepository;
    private final SourceDocumentRepository sourceDocumentRepository;
    private final ContentDomainRepository contentDomainRepository;

    /** CONTENT-03 뉴스 상세 */
    public NewsDetailResponse getNews(Long contentId) {
        // 1. 소식 + 원문 (없거나 NEWS 가 아니면 404)
        List<ContentSourceRow> rows = contentDocumentRepository.findWithDocuments(contentId, ContentType.NEWS);
        if (rows.isEmpty()) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
        ContentSourceRow row = rows.get(0); // 첫 번째 원문 (document_id 가 가장 작은 것)

        // 2. 첫 원문의 공공누리 유형 + 수집 기관 (원문이 없으면 둘 다 null)
        NewsSourceMeta meta = row.documentId() == null
                ? null
                : sourceDocumentRepository.findNewsSourceMeta(row.documentId()).orElse(null);
        String license = meta == null ? null : meta.getLicense();
        String organization = meta == null ? null : blankToNull(meta.getOrganization());

        // 3. 공공누리 제1유형일 때만 기사 전문 + 출처 문구 (아니면 저작권 때문에 요약만)
        String bodyText = PUBLIC_LICENSE.equalsIgnoreCase(license) ? blankToNull(row.bodyText()) : null;
        String licenseNote = bodyText == null ? null : buildLicenseNote(organization);

        // 4. 언론사: 부서 이름 → 없으면 수집 기관 / 요약: 원문 요약 → 없으면 미리보기
        String source = firstNonBlank(row.departmentName(), organization);
        String summary = firstNonBlank(row.summary(), row.preview());

        List<DomainItem> domains = contentDomainRepository
                .findByContentIdOrderByDomainRoleAscDomainCodeAsc(contentId)
                .stream()
                .map(DomainItem::from)
                .toList();

        return new NewsDetailResponse(
                row.contentId(),
                row.title(),
                row.analysis(),
                source,
                row.contentDate(),
                summary,
                bodyText,
                licenseNote,
                row.sourceUrl(),
                domains);
    }

    /** 첫 번째 값이 비어 있으면 두 번째 값 (둘 다 비면 null) */
    private static String firstNonBlank(String first, String second) {
        String value = blankToNull(first);
        return value != null ? value : blankToNull(second);
    }

    /** "" 이나 공백뿐인 값은 null 로 */
    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }

    /** 출처 문구. 기관 이름이 없으면 "출처 · null" 이 되지 않게 유형만 표시 */
    private static String buildLicenseNote(String organization) {
        return organization == null
                ? "출처 · 공공누리 제1유형"
                : "출처 · " + organization + " (공공누리 제1유형)";
    }
}