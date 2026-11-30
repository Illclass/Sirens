package com.safesiren.backend.user.repository;

import com.safesiren.backend.user.entity.User;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;
import org.springframework.data.jpa.repository.EntityGraph;

public interface UserRepository extends JpaRepository<User, Long> {

    // AUTH-01 로그인: 탈퇴 계정은 제외. 응답에 팀 정보가 필요하므로 team 을 한 번에 조회
    @EntityGraph(attributePaths = { "team", "workDomain" })
    Optional<User> findByEmailAndDeletedAtIsNull(String email);

    // 회원가입/이메일 중복 확인
    boolean existsByEmail(String email);

    // AUTH-04 내 정보: 팀·담당 분야를 한 번에 조회 (탈퇴 여부는 서비스에서 확인)
    @EntityGraph(attributePaths = {"team", "workDomain"})
    Optional<User> findWithTeamAndDomainById(Long id);
}
