package com.safesiren.backend.auth.dto;

/** 로그인/재발급 응답의 data 부분. Refresh 토큰은 본문이 아니라 쿠키로 내려간다. */
public record LoginResponse(String accessToken) {
}
