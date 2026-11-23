package com.safesiren.backend.content.service;

import com.safesiren.backend.content.dto.ContentListItem;
import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.global.common.PageResponse;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class ContentService {

    private final ContentRepository contentRepository;

    /**
     * CONTENT-01 전체 최신소식 목록
     */
    // @param type 탭 (null 이면 전체)
    // @param keyword 검색어 (null·공백이면 검색 안 함)
    // @param page 1부터
    // @param size 1~100

    public ContentListResponse getContents(ContentType type, String keyword, int page, int size) {
        // 1. 전체 탭이면 4종 전부, 아니면 고른 종류 하나
        List<ContentType> types = (type == null) ? List.of(ContentType.values()) : List.of(type);

        // 2. 검색어 → LIKE 패턴
        String pattern = toLikePattern(keyword);

        // 3·4. 명세 page(1부터) → Spring(0부터), 게시일 최신순 + 같은 날짜면 번호 큰 순
        Pageable pageable = PageRequest.of(page - 1, size,
                Sort.by(Sort.Order.desc("contentDate"), Sort.Order.desc("id")));

        Page<ContentListItem> result = contentRepository.search(types, pattern, pageable)
                .map(ContentListItem::from);

        // 5. 탭별 건수: 4종 모두 0으로 시작 → DB 결과로 덮어쓰기
        Map<ContentType, Long> countByType = new EnumMap<>(ContentType.class);
        for (ContentType t : ContentType.values()) {
            countByType.put(t, 0L);
        }
        contentRepository.countByType(pattern)
                .forEach(c -> countByType.put(c.type(), c.count()));

        return new ContentListResponse(PageResponse.of(result), countByType);
    }

    /**
     * 검색어 → LIKE 패턴
     * 없으면 "%"(전부), 있으면 "%검색어%"
     * 사용자가 입력한 %, _ 가 특수문자로 동작하지 않게 '!'로 감쌈 (쿼리의 escape '!' 와 짝)
     */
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
