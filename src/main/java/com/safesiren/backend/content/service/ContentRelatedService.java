package com.safesiren.backend.content.service;

import com.safesiren.backend.content.dto.RelatedLawResponse;
import com.safesiren.backend.content.dto.RelatedLawRow;
import com.safesiren.backend.content.repository.ContentLawArticleRepository;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.source.dto.LawSourceUrl;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 소식 상세 하단의 연관 법령(CONTENT-06) · 연관 뉴스(CONTENT-07) */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class ContentRelatedService {

    private final ContentRepository contentRepository;
    private final ContentLawArticleRepository contentLawArticleRepository;
    private final SourceDocumentRepository sourceDocumentRepository;

    /** CONTENT-06 연관 법령 */
    public List<RelatedLawResponse> getRelatedLaws(Long contentId) {
        // 1. 없는 소식이면 404 (있는데 연결된 법령이 없으면 아래에서 [] 반환)
        validateContentExists(contentId);

        // 2. 연결된 조문 조회 (법령 이름 → 조 순서)
        List<RelatedLawRow> rows = contentLawArticleRepository.findRelatedLaws(contentId);
        if (rows.isEmpty()) {
            return List.of(); // 빈 IN () 쿼리를 막기 위해 여기서 끝냄
        }

        // 3. 조문들의 법령 버전 키를 모아 원문 URL 을 한 번에 조회 → Map(버전 키 → URL)
        Set<String> lawKeys = rows.stream()
                .map(RelatedLawRow::lawKey)
                .collect(Collectors.toSet()); // 같은 법령 조문이 여러 개여도 키는 하나
        Map<String, String> urlByLawKey = sourceDocumentRepository.findLawSourceUrls(lawKeys).stream()
                .collect(Collectors.toMap(
                        LawSourceUrl::getLawKey,
                        LawSourceUrl::getSourceUrl,
                        (first, second) -> first)); // 원문이 2개 이상이면 먼저 나온 것 사용

        // 4. 조문마다 URL 붙여서 응답 (원문이 없으면 get 결과 null → sourceUrl null)
        return rows.stream()
                .map(row -> RelatedLawResponse.from(row, urlByLawKey.get(row.lawKey())))
                .toList();
    }

    /** 소식이 없으면 404 */
    private void validateContentExists(Long contentId) {
        if (!contentRepository.existsById(contentId)) {
            throw new BusinessException(ErrorCode.COMMON_NOT_FOUND);
        }
    }
}
