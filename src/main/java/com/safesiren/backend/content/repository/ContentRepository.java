package com.safesiren.backend.content.repository;

import com.safesiren.backend.content.dto.ContentTypeCount;
import com.safesiren.backend.content.entity.Content;
import com.safesiren.backend.content.entity.ContentType;
import java.util.List;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ContentRepository extends JpaRepository<Content, Long> {

    /**
     * CONTENT-01 목록 한 페이지
     * types : 보여줄 종류 (전체 탭이면 4종 전부)
     * pattern : 검색 패턴 ("%" = 검색 안 함, "%추락%" = 제목·미리보기에 '추락' 포함)
     * 정렬·페이지는 pageable 로 받음
     */
    @Query("""
            select c from Content c
            where c.contentType in :types
              and (lower(c.title) like :pattern escape '!'
                   or lower(c.preview) like :pattern escape '!')
            """)
    Page<Content> search(@Param("types") List<ContentType> types,
            @Param("pattern") String pattern,
            Pageable pageable);

    /**
     * CONTENT-01 탭별 건수 (countByType)
     * 다른 탭 숫자도 보여줘야 해서 종류 조건 없이 검색어 조건만 적용
     * 결과에 없는 종류(0건)는 Service 에서 0으로 채움
     */
    @Query("""
            select new com.safesiren.backend.content.dto.ContentTypeCount(c.contentType, count(c))
            from Content c
            where lower(c.title) like :pattern escape '!'
               or lower(c.preview) like :pattern escape '!'
            group by c.contentType
            """)
    List<ContentTypeCount> countByType(@Param("pattern") String pattern);
}
