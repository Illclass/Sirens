package com.safesiren.backend.report.dto;

/**
 * report.body_paragraphs (JSONB 배열) 의 블록 하나 — ReportBodyParser 가 안전하게 읽어서 만듦
 * - kind = LEAD : text 만 사용 (리드 문단)
 * - kind = SECTION : title, body, imageContentId, caption (분석 항목)
 * - kind = OTHER : title, body, imageContentId, caption (그 밖에 알아둘 소식)
 * 없거나 형식이 틀린 값은 null
 */
public record ReportBlock(
        String kind, // LEAD / SECTION / OTHER (파서가 대문자로 맞춤)
        String text, // LEAD 본문
        String title, // SECTION·OTHER 소제목
        String body, // SECTION·OTHER 본문 (문단은 \n\n 으로 구분 → 프론트가 나눔)
        Long imageContentId, // 사진으로 쓸 사이렌 소식 번호 (없으면 null)
        String caption // 사진 설명
) {
}