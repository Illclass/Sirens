package com.safesiren.backend.content.dto;

import java.time.Instant;

/** CONTENT-01 목록 쿼리 결과 한 줄 (목록에 필요한 칸만 가볍게 조회, getter 이름 = 쿼리 별칭) */
public interface ContentListRow {

    Long getContentId(); // 소식 번호 (content.content_id)

    String getContentType(); // 종류 글자: 'NEWS', 'LAW', 'SIREN', 'MOEL'

    String getTitle(); // 제목

    String getPreview(); // 본문 첫 줄 미리보기 (없으면 null)

    Instant getContentDate(); // 게시 일시. DB 에서는 "시간대 없는 절대 시각"으로 옴 → 응답 만들 때 한국 시간(+09:00)으로 바꿈
}
