package com.safesiren.backend.content.service;

import com.safesiren.backend.content.dto.ContentListItem;
import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.global.common.PageResponse;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.EnumMap;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class ContentService {

    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");

    private final ContentRepository contentRepository;

    /** CONTENT-01 전체 최신소식 목록 (type·keyword·date 가 null 이면 그 조건 없음) */
    public ContentListResponse getContents(ContentType type, String keyword, LocalDate date, int page, int size) {
        // 1. 탭 → 'NEWS' 같은 글자 (native 쿼리라 enum 대신 글자)
        String typeName = (type == null) ? null : type.name();

        // 2. 검색어 → LIKE 패턴
        String pattern = toLikePattern(keyword);

        // 3. 날짜 → 그날 0시 ~ 다음날 0시 (한국 시간). 없으면 null = 전체 기간
        String start = (date == null) ? null : startOfDay(date);
        String end = (date == null) ? null : startOfDay(date.plusDays(1));

        // 4. 페이지: 명세는 1부터, Spring 은 0부터
        Pageable pageable = PageRequest.of(page - 1, size);

        // 5. 목록 조회 → 응답 모양으로 변환
        Page<ContentListItem> result = contentRepository.search(typeName, pattern, start, end, pageable)
                .map(ContentListItem::from);

        // 6. 탭별 건수: 4종을 0으로 채우고 DB 결과로 덮어쓰기
        Map<ContentType, Long> countByType = new EnumMap<>(ContentType.class);
        for (ContentType t : ContentType.values()) {
            countByType.put(t, 0L);
        }
        contentRepository.countByType(pattern, start, end)
                .forEach(row -> countByType.put(ContentType.valueOf(row.getType()), row.getCount()));

        return new ContentListResponse(PageResponse.of(result), countByType);
    }

    /** 2026-10-07 → "2026-10-07T00:00+09:00" */
    private static String startOfDay(LocalDate date) {
        return date.atStartOfDay(SEOUL).toOffsetDateTime().toString();
    }

    /** 검색어 → "%검색어%" (없으면 "%"). 사용자가 입력한 %, _ 는 '!'로 이스케이프 */
    private static String toLikePattern(String keyword) {
        if (keyword == null || keyword.isBlank()) {
            return "%";
        }
        String escaped = keyword.trim().toLowerCase()
                .replace("!", "!!")
                .replace("%", "!%")
                .replace("_", "!_");
        return "%" + escaped + "%";
    }
}
