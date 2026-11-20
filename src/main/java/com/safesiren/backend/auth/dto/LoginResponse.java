package com.safesiren.backend.auth.dto;

/** 로그인(AUTH-01) 응답의 data 부분. Refresh 토큰은 본문이 아니라 쿠키로 내려간다. */
public record LoginResponse(String accessToken, long expiresIn, UserSummary user) {

    /** 로그인한 사용자 요약. 팀이 없으면 teamId, teamName 은 null */
    public record UserSummary(Long userId, String name, String role, Long teamId, String teamName, String domainCode, String domainName) {
    }
}
