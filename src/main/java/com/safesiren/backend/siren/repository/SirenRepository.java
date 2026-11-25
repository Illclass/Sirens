package com.safesiren.backend.siren.repository;

import com.safesiren.backend.siren.entity.Siren;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import java.util.Collection;
import java.util.List;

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

    /**
     * REPORT-02: 리포트 사진용 사이렌들을 소식 번호로 한 번에 조회 (사진마다 따로 조회하지 않음)
     * 사이렌이 아니거나 없는 번호는 결과에서 빠짐 → 서비스에서 image = null
     * join fetch content: 결과를 소식 번호로 묶을 때 추가 쿼리가 나가지 않게
     */
    @Query("""
            select s from Siren s
            join fetch s.content c
            where c.id in :contentIds
            """)
    List<Siren> findAllByContentIds(@Param("contentIds") Collection<Long> contentIds);
}
