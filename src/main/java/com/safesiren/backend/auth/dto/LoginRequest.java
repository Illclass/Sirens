package com.safesiren.backend.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;

/** 로그인 요청 본문 (AUTH-01). 검증 실패 시 400 COMMON_VALIDATION */
public record LoginRequest(
        @NotBlank @Email String email,
        @NotBlank String password) {
}
