package com.safesiren.backend.auth.dto;

/** 로그인(AUTH-01) 응답의 data 부분. Refresh 토큰은 본문이 아니라 쿠키로 내려간다. */
public record LoginResponse(String accessToken, long expiresIn, UserSummary user) {

    /**
     * 로그인한 사용자 요약 (명세 AUTH-01 순서)
     * 팀이 없으면 teamId·teamName, 담당 분야가 없으면 domainCode·domainName, 사진이 없으면 profileImageUrl 이 null
     */
    public record UserSummary(
            Long userId,
            String name,
            String email,
            String role,
            String profileImageUrl, // 프로필 사진 10분 주소, 없으면 null (로그인 직후 /users/me 를 다시 부르지 않게)
            String domainCode,
            String domainName,
            Long teamId,
            String teamName) {
    }
}
