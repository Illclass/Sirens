package com.safesiren.backend.siren.service;

import com.safesiren.backend.content.entity.Content;
import com.safesiren.backend.content.repository.ContentDomainRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.siren.dto.SirenDetailResponse;
import com.safesiren.backend.siren.dto.SirenDetailResponse.DomainItem;
import com.safesiren.backend.siren.entity.Siren;
import com.safesiren.backend.siren.repository.SirenRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용: 변경 감지 생략 → 조금 더 가벼움
public class SirenService {

    private final SirenRepository sirenRepository;
    private final ContentDomainRepository contentDomainRepository;
    private final S3UrlService s3UrlService;

    /** CONTENT-02 사이렌 상세 */
    public SirenDetailResponse getSiren(Long contentId) {
        // 1. 사이렌 + 소식 + 재해유형을 한 번에 조회 (없거나 SIREN 이 아니면 404)
        Siren siren = sirenRepository.findDetailByContentId(contentId)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));
        Content content = siren.getContent(); // join fetch 로 이미 채워져 있어 추가 쿼리 없음

        // 2. 이미지: 우리 S3 사본 우선, 없으면 외부 원본 주소, 둘 다 없으면 null
        String imageUrl = s3UrlService.presignGet(siren.getImageKey()); // key 가 null 이면 null 반환
        if (imageUrl == null) {
            imageUrl = siren.getSourceImageUrl();
        }

        // 3. 담당 분야 목록 (PRIMARY 먼저)
        List<DomainItem> domains = contentDomainRepository
                .findByContentIdOrderByDomainRoleAscDomainCodeAsc(contentId)
                .stream()
                .map(DomainItem::from)
                .toList();

        // 4. null 처리: 대책 목록은 빈 배열, 재해유형은 null 허용
        List<String> measures = siren.getPreventionMeasures() == null
                ? List.of()
                : siren.getPreventionMeasures();
        String accidentType = siren.getAccidentType() == null
                ? null
                : siren.getAccidentType().getName();

        return new SirenDetailResponse(
                content.getId(),
                content.getTitle(),
                content.getAnalysis(),
                siren.getDescription(),
                siren.getAccidentDate(),
                siren.getAccidentTime(),
                siren.getPublishedDate(),
                siren.getRegion(),
                siren.getIndustry(),
                accidentType,
                siren.getCauseObject(),
                imageUrl,
                siren.getSourceImageUrl(),
                measures,
                domains);
    }
}
