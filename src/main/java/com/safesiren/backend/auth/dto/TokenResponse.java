package com.safesiren.backend.auth.dto;

/** 토큰 재발급(AUTH-02) 응답의 data 부분. 사용자 정보 없이 토큰과 만료시간(초)만 담는다. */
public record TokenResponse(String accessToken, long expiresIn) {
}
