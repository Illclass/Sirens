package com.safesiren.backend.workdomain.dto;

import com.safesiren.backend.workdomain.entity.WorkDomain;

/**
 * COMMON-01 담당 분야 한 개
 * - name: 화면 표시용 공식 이름 (DB 기준, 프론트에 박아 두지 않음)
 * - tasksDescription: 담당 업무 상세 (화면에는 안 씀, AI 분류 참고용)
 */
public record WorkDomainResponse(
        String code, // "M1" ~ "M7"
        String name, // "경영·KPI"
        String tasksDescription) {

    public static WorkDomainResponse from(WorkDomain domain) {
        return new WorkDomainResponse(domain.getCode(), domain.getName(), domain.getTasksDescription());
    }
}