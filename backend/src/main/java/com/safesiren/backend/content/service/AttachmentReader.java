package com.safesiren.backend.content.service;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.repository.ContentAttachmentRepository;
import com.safesiren.backend.global.s3.S3UrlService;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 소식의 첨부파일 목록 (상세 공용: CONTENT-04 훈령·예규·고시, CONTENT-05 고용노동부)
 * 열기 주소: 우리 S3 사본이 있으면 10분짜리 presigned URL, 없으면 원래 다운로드 주소
 */
@Component
@RequiredArgsConstructor
public class AttachmentReader {

    private final ContentAttachmentRepository contentAttachmentRepository;
    private final S3UrlService s3UrlService;

    /** 첨부파일 번호 순, 없으면 [] */
    public List<AttachmentItem> read(Long contentId) {
        return contentAttachmentRepository.findAttachments(contentId)
                .stream()
                .map(da -> {
                    String url = s3UrlService.presignGet(da.getStorageKey()); // 키가 null 이면 null
                    return AttachmentItem.of(da, url != null ? url : da.getSourceUrl());
                })
                .toList();
    }
}
