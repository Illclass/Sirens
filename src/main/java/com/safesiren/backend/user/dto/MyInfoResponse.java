package com.safesiren.backend.user.dto;

/** AUTH-04 내 정보 응답의 data 부분. 팀·담당 분야가 없으면 null */
public record MyInfoResponse(
        Long userId, // users.user_id
        String name, // users.name
        String email, // users.email
        String role, // "ADMIN" 또는 "USER" (화면 문구 변환은 프론트)
        String profileImageUrl, // users.image_key → 10분짜리 주소, 없으면 null
        TeamInfo team, // 소속 팀, 없으면 null
        DomainInfo domain) { // 담당 분야, 없으면 null


    /** "team": { "teamId": 1, "name": "안전보건기획팀" } */
    public record TeamInfo(Long teamId, String name) {
    }

    /** "domain": { "code": "M5", "name": "위험성평가·재해 대응" } */
    public record DomainInfo(String code, String name) {
    }
}
