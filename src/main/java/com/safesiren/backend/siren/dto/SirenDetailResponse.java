package com.safesiren.backend.siren.dto;

import com.fasterxml.jackson.annotation.JsonFormat;
import com.safesiren.backend.content.dto.DomainItem;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;

/** CONTENT-02 사이렌 상세 응답 */
public record SirenDetailResponse(
        Long contentId,
        String title, // content.title
        String analysis, // content.analysis (AI 분석, 없으면 null)
        String description, // 사고 개요
        LocalDate accidentDate, // "2026-11-20"
        @JsonFormat(pattern = "HH:mm:ss") LocalTime accidentTime, // "14:30:00" (붙이지 않으면 초가 0일 때 "14:30"으로 나옴)
        LocalDate publishedDate,
        String region,
        String industry,
        String accidentType, // 재해유형 이름 (예: '추락'), 없으면 null
        String causeObject,
        String imageUrl, // S3 presigned URL, 없으면 원본 주소
        String sourceImageUrl, // 외부 원본 포스터 주소
        List<String> preventionMeasures, // 없으면 []
        List<DomainItem> domains // 담당 분야 (PRIMARY 먼저)
) {
}
