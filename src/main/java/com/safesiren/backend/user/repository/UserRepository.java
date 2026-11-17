package com.safesiren.backend.user.repository;

import com.safesiren.backend.user.entity.User;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.Optional;
import com.safesiren.backend.user.entity.UserStatus;
import java.util.List;

public interface UserRepository extends JpaRepository<User, Long> {

    // AUTH-01 로그인: 탈퇴 계정은 제외 (AUTH_LOGIN_FAILED 처리)
    Optional<User> findByEmailAndDeletedAtIsNull(String email);

    // 회원가입/이메일 중복 확인
    boolean existsByEmail(String email);

    // DISPATCH-01: 팀별 활성 인원수
    long countByTeamIdAndStatusAndDeletedAtIsNull(Long teamId, UserStatus status);

    // DISPATCH-02: 개별 담당자 후보 목록
    List<User> findByStatusAndDeletedAtIsNull(UserStatus status);
}
