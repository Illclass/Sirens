package com.safesiren.backend.siren.repository;

import com.safesiren.backend.siren.entity.Siren;
import java.util.Optional;
import java.util.Collection;
import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface SirenRepository extends JpaRepository<Siren, UUID> { // Siren 의 PK 타입이 UUID

    /**
     * CONTENT-02 사이렌 상세
     * - join fetch s.content : content 는 반드시 있어야 함 (inner join)
     * - left join fetch s.accidentType : 재해유형은 없어도 됨 (left join → null 허용)
     * - contentType 이 SIREN 인 것만: /sirens/1 처럼 뉴스 번호로 부르면 결과 없음 → 404
     * - sirens 행이 없는 소식도 결과 없음 → 404
     * JPQL 에서 enum 상수는 패키지까지 전체 이름으로 써야 함
     */
    @Query("""
            select s from Siren s
            join fetch s.content c
            left join fetch s.accidentType
            where c.id = :contentId
              and c.contentType = com.safesiren.backend.content.entity.ContentType.SIREN
            """)
    Optional<Siren> findDetailByContentId(@Param("contentId") Long contentId);

    /** 에이전트 브리핑: 사이렌 UUID → 소식 번호(content_id). 그날 사이렌을 쿼리 1번으로 한꺼번에 */
    @Query("select s.id as sirenId, s.content.id as contentId from Siren s where s.id in :ids")
    List<SirenContentIdRow> findContentIdsBySirenIds(@Param("ids") Collection<UUID> ids);

    /** findContentIdsBySirenIds 결과 한 줄 */
    interface SirenContentIdRow {
        UUID getSirenId();

        Long getContentId();
    }

}
