package com.safesiren.backend.user.entity;

import com.safesiren.backend.global.common.BaseTimeEntity;
import com.safesiren.backend.team.entity.Team;
import com.safesiren.backend.workdomain.entity.WorkDomain;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Table(name = "users")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class User extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "user_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "team_id")
    private Team team;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "domain_code")
    private WorkDomain workDomain;

    @Column(nullable = false, length = 255, unique = true)
    private String email;

    @Column(name = "password_hash", nullable = false, length = 255)
    private String passwordHash;

    @Column(nullable = false, length = 100)
    private String name;

    @Column(name = "image_key", length = 500)
    private String  imageKey;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 50)
    private UserRole role = UserRole.USER;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 50)
    private UserStatus status = UserStatus.ACTIVE;

    @Column(name = "suspended_at")
    private OffsetDateTime suspendedAt;

    @Column(name = "last_login_at")
    private OffsetDateTime lastLoginAt;

    @Column(name = "deleted_at")
    private OffsetDateTime deletedAt;

    @Builder
    public User(Team team, WorkDomain workDomain, String email, String passwordHash, String name, String imageKey) {
        this.team = team;
        this.workDomain = workDomain;
        this.email = email;
        this.passwordHash = passwordHash;
        this.name = name;
        this.imageKey = imageKey;
    }

    /** 로그인 성공 시 마지막 로그인 시각을 갱신한다. */
    public void updateLastLogin() {
        this.lastLoginAt = OffsetDateTime.now();
    }

}
