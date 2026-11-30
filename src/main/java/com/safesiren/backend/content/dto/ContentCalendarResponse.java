package com.safesiren.backend.content.dto;

import com.safesiren.backend.content.entity.ContentType;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * CONTENT-08 응답 (홈 달력)
 * - totalByType·countByType: 4종 항상 포함 (없으면 0)
 * - days: 소식이 1건 이상인 날만, 날짜 오름차순 (없는 날은 프론트가 0으로 채움)
 */
public record ContentCalendarResponse(
        String month,                       // "2026-11"
        long total,                         // 그달 전체 (totalByType 합)
        Map<ContentType, Long> totalByType, // 그달 종류별 합계
        List<Day> days) {

    public record Day(
            LocalDate date,                     // "2026-11-01" (KST)
            long total,                         // 그날 전체 → 달력 칸 색
            Map<ContentType, Long> countByType) { // 그날 종류별 → 도넛·누적 막대
    }
}