package com.safesiren.backend.content.service;

import com.safesiren.backend.content.dto.ContentListItem;
import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.global.common.PageResponse;
import com.safesiren.backend.content.dto.ContentCalendarResponse;
import com.safesiren.backend.content.repository.ContentRepository.CalendarCountRow;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.exception.ErrorResponse;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.YearMonth;
import java.util.List;
import java.util.TreeMap;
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

    /** CONTENT-01 전체 최신소식 목록 (type·keyword·date·from·to 가 null 이면 그 조건 없음) */
    public ContentListResponse getContents(ContentType type, String keyword, LocalDate date,
            LocalDate from, LocalDate to, int page, int size) {
        // 1. 탭 → 'NEWS' 같은 글자 (native 쿼리라 enum 대신 글자)
        String typeName = (type == null) ? null : type.name();

        // 2. 검색어 → LIKE 패턴
        String pattern = toLikePattern(keyword);

        // 3. 기간: 홈은 date(하루), 아카이빙은 from·to(그날 포함). 둘을 섞으면 400
        if (date != null && (from != null || to != null)) {
            throw invalid("date", "date와 from·to는 함께 쓸 수 없습니다.");
        }
        if (from != null && to != null && from.isAfter(to)) {
            throw invalid("from", "시작일이 종료일보다 늦습니다.");
        }
        if (date != null) { // 하루 = 시작일과 종료일이 같은 기간
            from = date;
            to = date;
        }
        // 시작일 0시 ~ 종료일 다음날 0시 (한국 시간). 없는 쪽은 null = 그쪽 제한 없음
        String start = (from == null) ? null : startOfDay(from);
        String end = (to == null) ? null : startOfDay(to.plusDays(1));

        // 4. 페이지: 명세는 1부터, Spring 은 0부터
        Pageable pageable = PageRequest.of(page - 1, size);

        // 5. 목록 조회 → 응답 모양으로 변환
        Page<ContentListItem> result = contentRepository.search(typeName, pattern, start, end, pageable)
                .map(ContentListItem::from);

        // 6. 탭별 건수: 4종을 0으로 채우고 DB 결과로 덮어쓰기
        Map<ContentType, Long> countByType = zeroCounts();
        contentRepository.countByType(pattern, start, end)
                .forEach(row -> countByType.put(ContentType.valueOf(row.getType()), row.getCount()));

        return new ContentListResponse(PageResponse.of(result), countByType);
    }

    /** CONTENT-08 홈 달력: 한 달 날짜별·종류별 수집 건수 */
    public ContentCalendarResponse getCalendar(YearMonth month) {
        // 1. 그달 1일 0시 ~ 다음 달 1일 0시 (한국 시간). 12월이면 다음 해 1월 1일까지
        String start = startOfDay(month.atDay(1));
        String end = startOfDay(month.plusMonths(1).atDay(1));

        // 2. 날짜×종류별 건수 (쿼리 1번)
        List<CalendarCountRow> rows = contentRepository.countByDayAndType(start, end);

        // 3. 날짜별로 묶기 (TreeMap = 날짜 오름차순) + 그달 종류별 합계
        Map<LocalDate, Map<ContentType, Long>> byDay = new TreeMap<>();
        Map<ContentType, Long> totalByType = zeroCounts();
        for (CalendarCountRow row : rows) {
            ContentType type = ContentType.valueOf(row.getType());
            byDay.computeIfAbsent(row.getDay(), d -> zeroCounts()).put(type, row.getCount());
            totalByType.merge(type, row.getCount(), Long::sum);
        }

        // 4. 응답 모양으로
        List<ContentCalendarResponse.Day> days = byDay.entrySet().stream()
                .map(e -> new ContentCalendarResponse.Day(e.getKey(), sum(e.getValue()), e.getValue()))
                .toList();
        return new ContentCalendarResponse(month.toString(), sum(totalByType), totalByType, days);
    }

    /** 4종을 모두 0으로 채운 건수 */
    private static Map<ContentType, Long> zeroCounts() {
        Map<ContentType, Long> counts = new EnumMap<>(ContentType.class);
        for (ContentType t : ContentType.values()) {
            counts.put(t, 0L);
        }
        return counts;
    }

    /** 종류별 건수의 합 */
    private static long sum(Map<ContentType, Long> counts) {
        return counts.values().stream().mapToLong(Long::longValue).sum();
    }

    /** 2026-10-07 → "2026-10-07T00:00+09:00" */
    private static String startOfDay(LocalDate date) {
        return date.atStartOfDay(SEOUL).toOffsetDateTime().toString();
    }

    /** 400 COMMON_VALIDATION + 틀린 칸 */
    private static BusinessException invalid(String field, String reason) {
        return new BusinessException(ErrorCode.COMMON_VALIDATION,
                List.of(new ErrorResponse.FieldError(field, reason)));
    }

    /** 검색어 → "%검색어%" (없으면 null → 쿼리에서 검색 조건을 아예 건너뜀). 사용자가 입력한 %, _ 는 '!'로 이스케이프 */
    private static String toLikePattern(String keyword) {
        if (keyword == null || keyword.isBlank()) {
            return null;
        }
        String escaped = keyword.trim().toLowerCase()
                .replace("!", "!!")
                .replace("%", "!%")
                .replace("_", "!_");
        return "%" + escaped + "%";
    }
}
