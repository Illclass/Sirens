package com.safesiren.backend.auth.controller;

import com.safesiren.backend.auth.dto.LoginRequest;
import com.safesiren.backend.auth.dto.LoginResponse;
import com.safesiren.backend.auth.service.AuthService;
import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.global.security.JwtProvider;
import jakarta.validation.Valid;
import java.time.Duration;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import com.safesiren.backend.auth.dto.TokenResponse;

/** 인증 API 진입점. 요청/응답 변환만 하고 실제 로직은 AuthService 에 맡긴다. */
@RestController
@RequestMapping("/auth")
@RequiredArgsConstructor
public class AuthController {

    private static final String REFRESH_COOKIE = "refreshToken";

    private final AuthService authService;
    private final JwtProvider jwtProvider;

    /** AUTH-01 로그인: Access 는 본문, Refresh 는 HttpOnly 쿠키로 내려준다. */
    @PostMapping("/login")
    public ResponseEntity<ApiResponse<LoginResponse>> login(@Valid @RequestBody LoginRequest req) {
        var result = authService.login(req);
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, refreshCookie(result.refreshToken()).toString())
                .body(ApiResponse.of(result.body()));
    }

    /**
     * AUTH-02 토큰 재발급: 쿠키의 Refresh 토큰으로 새 Access + 새 Refresh 발급
     * 다른 탭이 방금 교체한 경우(refreshToken 이 null)는 쿠키를 건드리지 않는다 (그 탭이 이미 새 쿠키를 받음)
     */
    @PostMapping("/refresh")
    public ResponseEntity<ApiResponse<TokenResponse>> refresh(
            @CookieValue(name = REFRESH_COOKIE, required = false) String refreshToken) {
        var result = authService.refresh(refreshToken);
        var response = ResponseEntity.ok();
        if (result.refreshToken() != null) {
            response.header(HttpHeaders.SET_COOKIE, refreshCookie(result.refreshToken()).toString());
        }
        return response.body(ApiResponse.of(result.body()));
    }

    /** Refresh 쿠키 (유효기간 = Refresh 토큰 유효기간 14일) */
    private ResponseCookie refreshCookie(String token) {
        return cookie(token, Duration.ofMillis(jwtProvider.getRefreshExpirationMs()));
    }

    /**
     * AUTH-03 로그아웃: Redis 의 Refresh 삭제 + 브라우저 쿠키 만료(maxAge 0). 응답은 항상 204
     * Access 토큰이 만료돼도 로그아웃할 수 있도록, 사용자는 Refresh 쿠키에서 찾는다 (쿠키가 없어도 204)
     */
    @PostMapping("/logout")
    public ResponseEntity<Void> logout(
            @CookieValue(name = REFRESH_COOKIE, required = false) String refreshToken) {
        authService.logout(refreshToken);
        return ResponseEntity.noContent()
                .header(HttpHeaders.SET_COOKIE, cookie("", Duration.ZERO).toString())
                .build();
    }

    /** 명세의 쿠키 규칙: HttpOnly; Secure; SameSite=Strict; Path=/api/auth */
    private ResponseCookie cookie(String value, Duration maxAge) {
        return ResponseCookie.from(REFRESH_COOKIE, value)
                .httpOnly(true).secure(true).sameSite("Strict")
                .path("/api/auth").maxAge(maxAge).build();
    }
}
