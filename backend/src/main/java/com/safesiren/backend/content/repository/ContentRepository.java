package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.ContentListRow;
import com.safesiren.backend.content.entity.Content;
import java.util.List;
import java.time.LocalDate;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ContentRepository extends JpaRepository<Content, Long> {

    /** 목록·건수에서 법령 원문(LAW_GO_KR_STATUTES 의 law_original) 게시글 제외 */
    String NOT_LAW_ORIGINAL = """
              and not exists (
                  select 1
                  from content_document cd
                  join source_document d on d.document_id = cd.document_id
                  join source_feed f on f.feed_id = d.feed_id
                  where c.content_type = 'LAW'
                    and cd.content_id = c.content_id
                    and f.code = 'LAW_GO_KR_STATUTES'
                    and d.document_kind = 'law_original')
            """;

    /**
     * 기간 필터: start(한국 시간 0시) 이상 ~ end(한국 시간 0시) 미만. 둘 다 각각 null 이면 그쪽 제한 없음
     * (홈 date = 그날 0시 ~ 다음날 0시, 아카이빙 from·to = 시작일 0시 ~ 종료일 다음날 0시, 한쪽만 올 수 있음)
     */
    String DATE_RANGE = """
              and (cast(:start as text) is null or c.content_date >= cast(:start as timestamptz))
              and (cast(:end as text) is null or c.content_date < cast(:end as timestamptz))
            """;

    /**
     * CONTENT-01 목록 한 페이지 (정렬: 게시일 최신순 → 번호 큰 순)
     * 원문 주소는 목록에서 주지 않음 → 상세(CONTENT-02~05)의 sourceUrl 사용 (홈도 상세를 거쳐 원문으로 이동)
     * 주의: pageable 에 Sort 를 넣으면 order by 중복으로 SQL 오류
     */
    @Query(value = """
            select c.content_id   as "contentId",
                   c.content_type as "contentType",
                   c.title        as "title",
                   c.preview      as "preview",
                   c.content_date as "contentDate"
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (cast(:pattern as text) is null
                   or lower(c.title) like cast(:pattern as text) escape '!'
                   or lower(c.preview) like cast(:pattern as text) escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL + """
            order by c.content_date desc, c.content_id desc
            """, countQuery = """
            select count(*)
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (cast(:pattern as text) is null
                   or lower(c.title) like cast(:pattern as text) escape '!'
                   or lower(c.preview) like cast(:pattern as text) escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL, nativeQuery = true)
    Page<ContentListRow> search(
        @Param("type") String type,       // 쿼리의 :type 자리에 들어감. 탭 ('NEWS' 등), 전체 탭이면 null
        @Param("pattern") String pattern, // 쿼리의 :pattern 자리. 검색 패턴 (null = 검색 안 함, "%추락%" = '추락' 포함)
        @Param("start") String start,     // 쿼리의 :start 자리. 시작일(또는 date) 한국 시간 0시 ("2026-11-01T00:00+09:00"), 없으면 null
        @Param("end") String end,         // 쿼리의 :end 자리. 종료일(또는 date) 다음날 한국 시간 0시 ("2026-12-01T00:00+09:00"), 없으면 null
        Pageable pageable);               // 몇 번째 페이지·몇 개씩 (쿼리 끝에 limit/offset 으로 자동으로 붙음)

    /** CONTENT-01 탭별 건수: 종류 조건 없이 검색어·날짜만 적용 (0건 종류는 Service 에서 0으로 채움) */
    @Query(value = """
            select c.content_type as "type", count(*) as "count"
            from content c
            where (cast(:pattern as text) is null
                   or lower(c.title) like cast(:pattern as text) escape '!'
                   or lower(c.preview) like cast(:pattern as text) escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL + """
            group by c.content_type
            """, nativeQuery = true)
    List<TypeCountRow> countByType(@Param("pattern") String pattern,
            @Param("start") String start,
            @Param("end") String end);

    /** CONTENT-08 홈 달력: 한 달 동안 날짜(KST)×종류별 건수
     * - start·end: 그달 1일 0시 ~ 다음 달 1일 0시 (한국 시간)
     * - 법령 원문 제외는 CONTENT-01 과 같은 상수 → 탭 건수와 달력 건수가 맞음
     * - ::date 는 JPA 가 :파라미터로 오해할 수 있어 cast 사용
     */
    @Query(value = """
            select cast(c.content_date at time zone 'Asia/Seoul' as date) as "day",
                   c.content_type                                         as "type",
                   count(*)                                               as "count"
            from content c
            where c.content_date >= cast(:start as timestamptz)
              and c.content_date <  cast(:end as timestamptz)
            """ + NOT_LAW_ORIGINAL + """
            group by 1, 2
            order by 1, 2
            """, nativeQuery = true)
    List<CalendarCountRow> countByDayAndType(@Param("start") String start, @Param("end") String end);

    /** countByType 결과 한 줄 (별칭은 큰따옴표로 감싸야 getter 와 연결됨) */
    interface TypeCountRow {
        String getType();

        Long getCount();
    }
    
    /** countByDayAndType 결과 한 줄 */
    interface CalendarCountRow {
        LocalDate getDay();

        String getType();

        Long getCount();
    }
}
