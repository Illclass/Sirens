package com.safesiren.backend.auth.controller;

import static org.hamcrest.Matchers.containsString;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;

import com.safesiren.backend.auth.dto.LoginRequest;
import com.safesiren.backend.auth.dto.LoginResponse;
import com.safesiren.backend.auth.dto.TokenResponse;
import com.safesiren.backend.auth.service.AuthService;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.global.security.JwtProvider;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** AUTH-02 재발급·AUTH-03 로그아웃 컨트롤러 테스트 (실제 보안 규칙 적용) */
@WebMvcTest(AuthController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class AuthControllerTest {

    private static final String URL = "/api/auth/logout";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AuthService authService;

    @MockBean
    private JwtProvider jwtProvider; // 컨트롤러·JwtAuthenticationFilter 가 필요로 함

    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰도_쿠키도_없어도_204_이고_쿠키를_만료시킴() throws Exception {
        mockMvc.perform(post(URL))
                .andExpect(status().isNoContent())
                .andExpect(header().string(HttpHeaders.SET_COOKIE, containsString("refreshToken=;")))
                .andExpect(header().string(HttpHeaders.SET_COOKIE, containsString("Max-Age=0")))
                .andExpect(header().string(HttpHeaders.SET_COOKIE, containsString("Path=/api/auth")));

        verify(authService).logout(isNull());
    }

    @Test
    void 쿠키가_있으면_그_값을_서비스로_넘김() throws Exception {
        mockMvc.perform(post(URL).cookie(new Cookie("refreshToken", "refresh-token")))
                .andExpect(status().isNoContent());

        verify(authService).logout("refresh-token");
    }

    @Test
    void Access_토큰이_만료돼도_401_이_아니라_204() throws Exception {
        given(jwtProvider.parse("expired-access")).willThrow(new JwtException("expired")); // 필터가 만료로 판단

        mockMvc.perform(post(URL)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer expired-access")
                        .cookie(new Cookie("refreshToken", "refresh-token")))
                .andExpect(status().isNoContent());

        verify(authService).logout("refresh-token");
    }

    /** 공통 405: 지원하지 않는 메서드 (명세 예시 GET /api/auth/login) */
    @Test
    void 지원하지_않는_메서드면_405_이고_Allow_헤더에_POST() throws Exception {
        mockMvc.perform(get("/api/auth/login"))
                .andExpect(status().isMethodNotAllowed())
                .andExpect(jsonPath("$.error.code").value("COMMON_METHOD_NOT_ALLOWED"))
                .andExpect(header().string(HttpHeaders.ALLOW, containsString("POST")));
    }

    /** AUTH-02: 교체했으면 새 Refresh 를 쿠키로 내려줌 */
    @Test
    void 재발급하면_새_Access_를_본문에_새_Refresh_를_쿠키로() throws Exception {
        given(authService.refresh("t1")).willReturn(
                new AuthService.RefreshResult(new TokenResponse("access", 1800), "t2"));

        mockMvc.perform(post("/api/auth/refresh").cookie(new Cookie("refreshToken", "t1")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.accessToken").value("access"))
                .andExpect(header().string(HttpHeaders.SET_COOKIE, containsString("refreshToken=t2")));
    }

    /** AUTH-02: 다른 탭이 방금 교체했으면 쿠키는 건드리지 않음 (그 탭이 받은 새 쿠키를 덮어쓰지 않게) */
    @Test
    void 다른_탭이_방금_교체했으면_Set_Cookie_없이_Access_만() throws Exception {
        given(authService.refresh("t1")).willReturn(
                new AuthService.RefreshResult(new TokenResponse("access", 1800), null));

        mockMvc.perform(post("/api/auth/refresh").cookie(new Cookie("refreshToken", "t1")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.accessToken").value("access"))
                .andExpect(header().doesNotExist(HttpHeaders.SET_COOKIE));
    }

    /** 공통: Content-Type 이 JSON 이 아니면 500 이 아니라 415 */
    @Test
    void JSON_이_아닌_요청이면_415_이고_COMMON_VALIDATION() throws Exception {
        mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.TEXT_PLAIN)
                        .content("email=a@test.com"))
                .andExpect(status().isUnsupportedMediaType())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"));
    }

    /** AUTH-01: 로그인 응답 user 에 profileImageUrl 키가 있음 (사진 없으면 null 로라도 내려감 → 프론트가 /users/me 를 다시 안 부름) */
    @Test
    void 로그인_응답_user_에_profileImageUrl_키가_있음() throws Exception {
        var user = new LoginResponse.UserSummary(7L, "테스트", "a@test.com", "USER", null, "M5", "분야", 1L, "팀");
        given(authService.login(any())).willReturn(
                new AuthService.LoginResult(new LoginResponse("access", 1800, user), "refresh"));

        mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"a@test.com\",\"password\":\"pw\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.profileImageUrl").hasJsonPath())
                .andExpect(jsonPath("$.data.user.profileImageUrl").isEmpty());
    }

    /** AUTH-01: 이메일 앞뒤 공백은 검증 전에 지워져 400 이 아니라 정상 처리 */
    @Test
    void 이메일_앞뒤_공백이_있어도_400_이_아니고_지운_값으로_로그인() throws Exception {
        var user = new LoginResponse.UserSummary(7L, "테스트", "a@test.com", "USER", null, "M5", "분야", 1L, "팀");
        given(authService.login(any())).willReturn(
                new AuthService.LoginResult(new LoginResponse("access", 1800, user), "refresh"));

        mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"  a@test.com  \",\"password\":\"pw\"}"))
                .andExpect(status().isOk());

        verify(authService).login(new LoginRequest("a@test.com", "pw"));
    }

}
