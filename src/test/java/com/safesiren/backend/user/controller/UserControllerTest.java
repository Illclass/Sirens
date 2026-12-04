package com.safesiren.backend.user.controller;

import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.user.dto.MyInfoResponse;
import com.safesiren.backend.user.service.UserService;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;

/** AUTH-04 컨트롤러 테스트: 401, 응답 JSON 모양(usage 없음) */
@WebMvcTest(UserController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class UserControllerTest {

    private static final String URL = "/api/users/me";

    @Autowired private MockMvc mockMvc;
    @MockBean private UserService userService;
    @MockBean private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 함
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(userService);
    }

    @Test
    void 로그인하면_명세의_필드로_내려가고_usage_는_없음() throws Exception {
        given(userService.getMyInfo(7L)).willReturn(new MyInfoResponse(
                7L, "정하준", "adminm5@test.com", "ADMIN", null,
                new MyInfoResponse.TeamInfo(1L, "안전보건기획팀"),
                new MyInfoResponse.DomainInfo("M5", "위험성평가·재해 대응")));

        mockMvc.perform(get(URL).with(loginAs(7L)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.userId").value(7))
                .andExpect(jsonPath("$.data.role").value("ADMIN"))
                .andExpect(jsonPath("$.data.profileImageUrl").isEmpty())
                .andExpect(jsonPath("$.data.team.name").value("안전보건기획팀"))
                .andExpect(jsonPath("$.data.domain.code").value("M5"))
                .andExpect(jsonPath("$.data.usage").doesNotExist()); // 명세에서 지운 필드
    }

    /** 실제 필터처럼 principal 에 userId(Long) 를 넣음 */
    private static RequestPostProcessor loginAs(Long userId) {
        return authentication(new UsernamePasswordAuthenticationToken(
                userId, null, List.of(new SimpleGrantedAuthority("ROLE_USER"))));
    }
}
