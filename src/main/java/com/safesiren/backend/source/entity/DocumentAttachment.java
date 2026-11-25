package com.safesiren.backend.source.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 원문 첨부파일. 수집 쪽이 채우고 백엔드는 조회만 한다.
 * external_file_key, sha256, extracted_text, processing_status 는 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "document_attachment")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DocumentAttachment {

    @Id
    @Column(name = "attachment_id")
    private Long id;

    @Column(name = "document_id", nullable = false)
    private Long documentId; // 어느 원문의 첨부인지 (source_document.document_id)

    @Column(name = "original_filename", columnDefinition = "TEXT")
    private String originalFilename; // 원래 파일 이름 (예: '동절기 사전점검표.pdf')

    @Column(name = "source_url", nullable = false, columnDefinition = "TEXT")
    private String sourceUrl; // 원래 다운로드 주소 (S3 사본이 없을 때 사용)

    @Column(name = "storage_key", columnDefinition = "TEXT")
    private String storageKey; // 우리 S3 키 (없으면 null)

    @Column(name = "mime_type", length = 150)
    private String mimeType; // 파일 종류 (예: 'application/pdf', 없으면 null)
}
