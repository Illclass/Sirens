package com.safesiren.backend.source.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDate;
import java.time.LocalTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 수집한 원문 게시글. 수집 쪽이 채우고 백엔드는 조회만 한다.
 * feed_id, external_id, source_category, metadata, raw_payload, payload_hash,
 * fetched_at, updated_at, processing_status 는 백엔드에서 안 써서 매핑하지 않음
 * (metadata 의 law_key 는 SourceDocumentRepository 네이티브 쿼리에서 직접 읽음)
 */
@Entity
@Table(name = "source_document")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class SourceDocument {

    @Id
    @Column(name = "document_id")
    private Long id;

    @Column(name = "source_url", nullable = false, columnDefinition = "TEXT")
    private String sourceUrl; // 원문 보기 링크

    @Column(name = "title", nullable = false, columnDefinition = "TEXT")
    private String title; // 원문 제목

    @Column(name = "document_kind", nullable = false, length = 100)
    private String documentKind; // 원문 종류 (예: 'law_original')

    @Column(name = "department_name", length = 200)
    private String departmentName; // 담당 부서 (상세에서 사용 예정)

    @Column(name = "contact_phone", length = 100)
    private String contactPhone; // 담당 연락처 (상세에서 사용 예정)

    @Column(name = "published_date")
    private LocalDate publishedDate; // 게시일

    @Column(name = "published_time")
    private LocalTime publishedTime; // 게시 시각

    @Column(name = "body_text", columnDefinition = "TEXT")
    private String bodyText; // 본문 (상세에서 사용 예정)

    @Column(name = "summary", columnDefinition = "TEXT")
    private String summary; // 요약 (상세에서 사용 예정)
}
