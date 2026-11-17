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
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 인증 API 진입점. 요청/응답 변환만 하고 실제 로직은 AuthService 에 맡긴다. */
@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private static final String REFRESH_COOKIE = "refreshToken";

    private final AuthService authService;
    private final JwtProvider jwtProvider;

    /** AUTH-01 로그인: Access 는 본문, Refresh 는 HttpOnly 쿠키로 내려준다. */
    @PostMapping("/login")
    public ResponseEntity<ApiResponse<LoginResponse>> login(@Valid @RequestBody LoginRequest req) {
        return withRefreshCookie(authService.login(req));
    }

    /** AUTH-02 토큰 재발급: 쿠키의 Refresh 토큰으로 새 토큰 쌍 발급 */
    @PostMapping("/refresh")
    public ResponseEntity<ApiResponse<LoginResponse>> refresh(
            @CookieValue(name = REFRESH_COOKIE, required = false) String refreshToken) {
        return withRefreshCookie(authService.refresh(refreshToken));
    }

    /** AUTH-03 로그아웃: Redis 의 Refresh 삭제 + 브라우저 쿠키 만료(maxAge 0). 응답은 204 */
    @PostMapping("/logout")
    public ResponseEntity<Void> logout(@AuthenticationPrincipal Long userId) { // 필터가 넣어준 userId
        authService.logout(userId);
        return ResponseEntity.noContent()
                .header(HttpHeaders.SET_COOKIE, cookie("", Duration.ZERO).toString())
                .build();
    }

    /** 200 응답 + Refresh 쿠키 설정 + Access 토큰 본문 */
    private ResponseEntity<ApiResponse<LoginResponse>> withRefreshCookie(AuthService.TokenPair tokens) {
        ResponseCookie cookie = cookie(tokens.refreshToken(),
                Duration.ofMillis(jwtProvider.getRefreshExpirationMs()));
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, cookie.toString())
                .body(ApiResponse.of(new LoginResponse(tokens.accessToken())));
    }

    /** 명세의 쿠키 규칙: HttpOnly; Secure; SameSite=Strict; Path=/api/auth */
    private ResponseCookie cookie(String value, Duration maxAge) {
        return ResponseCookie.from(REFRESH_COOKIE, value)
                .httpOnly(true).secure(true).sameSite("Strict")
                .path("/api/auth").maxAge(maxAge).build();
    }
}
