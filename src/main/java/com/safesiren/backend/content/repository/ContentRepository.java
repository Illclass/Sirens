package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.entity.Content;
import java.util.List;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ContentRepository extends JpaRepository<Content, Long> {

    /**
     * 목록·건수에서 빼는 글: 법령 원문(LAW_GO_KR_STATUTES 의 law_original)에서 만든 LAW 게시글
     * (사이렌·리포트의 "관련 법령" 연결용 데이터라 최신소식 목록에는 안 보여줌)
     */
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
     * CONTENT-01 목록 한 페이지
     * type : 탭 (ContentType.name(), 전체 탭이면 null)
     * pattern : 검색 패턴 ("%" = 검색 안 함, "%추락%" = 제목·미리보기에 '추락' 포함)
     * 정렬은 쿼리에 고정 (게시일 최신순 → 번호 큰 순), 페이지는 pageable 로 받음
     * 주의: pageable 에 Sort 를 넣으면 order by 가 중복되어 SQL 오류 → 반드시 정렬 없이 넘길 것
     */
    @Query(value = """
            select c.*
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + NOT_LAW_ORIGINAL + """
            order by c.content_date desc, c.content_id desc
            """, countQuery = """
            select count(*)
            from content c
            where (cast(:type as text) is null or c.content_type = cast(:type as text))
              and (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + NOT_LAW_ORIGINAL, nativeQuery = true)
    Page<Content> search(@Param("type") String type,
            @Param("pattern") String pattern,
            Pageable pageable);

    /**
     * CONTENT-01 탭별 건수 (countByType)
     * 다른 탭 숫자도 보여줘야 해서 종류 조건 없이 검색어 조건만 적용
     * 결과에 없는 종류(0건)는 Service 에서 0으로 채움
     */
    @Query(value = """
            select c.content_type as "type", count(*) as "count"
            from content c
            where (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """ + NOT_LAW_ORIGINAL + """
            group by c.content_type
            """, nativeQuery = true)
    List<TypeCountRow> countByType(@Param("pattern") String pattern);

    /** countByType 결과 한 줄 (별칭은 큰따옴표로 감싸야 getter 와 연결됨) */
    interface TypeCountRow {
        String getType(); // DB 의 content_type 글자 ('NEWS' 등)

        Long getCount();
    }
}
