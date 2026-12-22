package com.safesiren.backend.user.repository;

import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserRole;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface UserRepository extends JpaRepository<User, Long> {

    // AUTH-01 로그인: 탈퇴 계정은 제외. 응답에 팀 정보가 필요하므로 team 을 한 번에 조회
    @EntityGraph(attributePaths = { "team", "workDomain" })
    Optional<User> findByEmailAndDeletedAtIsNull(String email);

    // 회원가입/이메일 중복 확인
    boolean existsByEmail(String email);

    // AUTH-04 내 정보: 팀·담당 분야를 한 번에 조회 (탈퇴 여부는 서비스에서 확인)
    @EntityGraph(attributePaths = {"team", "workDomain"})
    Optional<User> findWithTeamAndDomainById(Long id);

    // 요청마다 토큰 확인용: 탈퇴 안 했고 ACTIVE 인 사용자의 "지금" 권한 (아니면 빈 값)
    @Query("""
            select u.role from User u
            where u.id = :id
              and u.deletedAt is null
              and u.status = com.safesiren.backend.user.entity.UserStatus.ACTIVE
            """)
    Optional<UserRole> findActiveRoleById(@Param("id") Long id);
}
