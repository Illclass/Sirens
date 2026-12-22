package com.safesiren.backend.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;

/** 로그인 요청 본문 (AUTH-01). 검증 실패 시 400 COMMON_VALIDATION */
public record LoginRequest(
        @NotBlank @Email String email,
        @NotBlank String password) {

    /** 이메일 앞뒤 공백은 검증(@Email) 전에 지움 → " a@test.com " 도 400 이 아니라 정상 로그인 */
    public LoginRequest {
        email = email == null ? null : email.trim();
    }
}
