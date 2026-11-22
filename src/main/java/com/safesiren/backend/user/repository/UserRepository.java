package com.safesiren.backend.user.repository;

import com.safesiren.backend.user.entity.User;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;
import com.safesiren.backend.user.entity.UserStatus;
import java.util.List;
import org.springframework.data.jpa.repository.EntityGraph;

public interface UserRepository extends JpaRepository<User, Long> {

    // AUTH-01 로그인: 탈퇴 계정은 제외. 응답에 팀 정보가 필요하므로 team 을 한 번에 조회
    @EntityGraph(attributePaths = { "team", "workDomain" })
    Optional<User> findByEmailAndDeletedAtIsNull(String email);

    // 회원가입/이메일 중복 확인
    boolean existsByEmail(String email);

    // DISPATCH-01: 팀별 활성 인원수
    long countByTeamIdAndStatusAndDeletedAtIsNull(Long teamId, UserStatus status);

    // DISPATCH-02: 개별 담당자 후보 목록
    List<User> findByStatusAndDeletedAtIsNull(UserStatus status);

    // AUTH-04 내 정보: 팀·담당 분야를 한 번에 조회 (탈퇴 여부는 서비스에서 확인)
    @EntityGraph(attributePaths = {"team", "workDomain"})
    Optional<User> findWithTeamAndDomainById(Long id);
}
