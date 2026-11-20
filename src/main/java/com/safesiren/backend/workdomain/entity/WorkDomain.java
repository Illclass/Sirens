package com.safesiren.backend.workdomain.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

@Entity
@Table(name = "work_domain")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EntityListeners(AuditingEntityListener.class)
public class WorkDomain {

    @Id
    @Column(name = "domain_code", length = 20)
    private String code;

    @Column(nullable = false, length = 100, unique = true)
    private String name;

    @Column(name = "tasks_description", nullable = false, columnDefinition = "TEXT")
    private String tasksDescription;

    @CreatedDate
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Builder
    public WorkDomain(String code, String name, String tasksDescription) {
        this.code = code;
        this.name = name;
        this.tasksDescription = tasksDescription;
    }
}