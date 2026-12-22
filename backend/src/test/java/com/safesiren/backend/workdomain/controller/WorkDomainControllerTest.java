package com.safesiren.backend.workdomain.controller;

import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.workdomain.dto.WorkDomainResponse;
import com.safesiren.backend.workdomain.service.WorkDomainService;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** COMMON-01 컨트롤러 테스트 (실제 보안 규칙 적용) */
@WebMvcTest(WorkDomainController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class WorkDomainControllerTest {

    private static final String URL = "/api/domains";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private WorkDomainService workDomainService;

    @MockBean
    private JwtProvider jwtProvider; // JwtAuthenticationFilter 가 필요로 함
    
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        verifyNoInteractions(workDomainService);
    }

    @Test
    void 로그인하면_분야_목록을_data_배열로_줌() throws Exception {
        given(workDomainService.getDomains()).willReturn(List.of(
                new WorkDomainResponse("M1", "경영·KPI", "안전보건 경영계획·KPI")));

        mockMvc.perform(get(URL).with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].code").value("M1"))
                .andExpect(jsonPath("$.data[0].name").value("경영·KPI"))
                .andExpect(jsonPath("$.data[0].tasksDescription").value("안전보건 경영계획·KPI"));
    }
}