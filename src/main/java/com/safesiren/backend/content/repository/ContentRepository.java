package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.ContentListRow;
import com.safesiren.backend.content.entity.Content;
import java.util.List;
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
     * 날짜 필터: 그날 한국 시간 0시 이상 ~ 다음날 0시 미만. start 가 null 이면 조건 무시(전체 기간)
     * null 을 날짜 타입으로 넘기면 PostgreSQL 오류가 날 수 있어 글자로 받고 쿼리에서 변환
     */
    String DATE_RANGE = """
              and (cast(:start as text) is null
                   or (c.content_date >= cast(:start as timestamptz)
                       and c.content_date < cast(:end as timestamptz)))
            """;

    /**
     * CONTENT-01 목록 한 페이지 (정렬: 게시일 최신순 → 번호 큰 순)
     * sourceUrl: 사이렌은 null, 나머지는 첫 원문(document_id 가장 작은 것) 주소
     * select 안에서 같이 가져와서 한 페이지를 쿼리 한 번으로 조회 (N+1 없음)
     * 주의: pageable 에 Sort 를 넣으면 order by 중복으로 SQL 오류
     */
    @Query(value = """
            select c.content_id   as "contentId",
                   c.content_type as "contentType",
                   c.title        as "title",
                   c.preview      as "preview",
                   c.content_date as "contentDate",
                   case when c.content_type = 'SIREN' then null
                        else (select d.source_url
                              from content_document cd
                              join source_document d on d.document_id = cd.document_id
                              where cd.content_id = c.content_id
                              order by d.document_id
                              limit 1)
                   end            as "sourceUrl"
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL + """
            order by c.content_date desc, c.content_id desc
            """, countQuery = """
            select count(*)
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL, nativeQuery = true)
    Page<ContentListRow> search(
        @Param("type") String type,       // 쿼리의 :type 자리에 들어감. 탭 ('NEWS' 등), 전체 탭이면 null
        @Param("pattern") String pattern, // 쿼리의 :pattern 자리. 검색 패턴 ("%" = 검색 안 함, "%추락%" = '추락' 포함)
        @Param("start") String start,     // 쿼리의 :start 자리. 그날 한국 시간 0시 ("2026-10-07T00:00+09:00"), 날짜 없으면 null
        @Param("end") String end,         // 쿼리의 :end 자리. 다음날 한국 시간 0시 ("2026-10-08T00:00+09:00"), 날짜 없으면 null
        Pageable pageable);               // 몇 번째 페이지·몇 개씩 (쿼리 끝에 limit/offset 으로 자동으로 붙음)

    /** CONTENT-01 탭별 건수: 종류 조건 없이 검색어·날짜만 적용 (0건 종류는 Service 에서 0으로 채움) */
    @Query(value = """
            select c.content_type as "type", count(*) as "count"
            from content c
            where (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + DATE_RANGE + NOT_LAW_ORIGINAL + """
            group by c.content_type
            """, nativeQuery = true)
    List<TypeCountRow> countByType(@Param("pattern") String pattern,
            @Param("start") String start,
            @Param("end") String end);

    /** countByType 결과 한 줄 (별칭은 큰따옴표로 감싸야 getter 와 연결됨) */
    interface TypeCountRow {
        String getType();

        Long getCount();
    }
}
