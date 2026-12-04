package com.safesiren.backend.law.controller;

import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.law.dto.LawDetailResponse;
import com.safesiren.backend.law.service.LawDetailService;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** CONTENT-04 컨트롤러 테스트: 401, 404, INSTRUCTION JSON 모양 */
@WebMvcTest(LawController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class LawControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private LawDetailService lawDetailService;
    @MockBean private JwtProvider jwtProvider;
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get("/api/laws/2770"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
    }

    @Test
    void 없는_법령이면_404() throws Exception {
        given(lawDetailService.getLaw(9999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get("/api/laws/9999").with(user("1").roles("USER")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }

    @Test
    void INSTRUCTION_은_명세의_필드로_내려가고_domains_는_없음() throws Exception {
        given(lawDetailService.getLaw(2770L)).willReturn(new LawDetailResponse.Instruction(
                2770L, "INSTRUCTION", "사업장 위험성평가에 관한 지침 전부개정", null,
                OffsetDateTime.parse("2026-11-04T00:00:00+09:00"),
                "고시", "고용노동부고시 제73호", "산재예방지원과", "본문",
                List.of(new AttachmentItem("전문.hwpx", "HWPX", "https://www.moel.go.kr/file")),
                "https://www.moel.go.kr/view"));

        mockMvc.perform(get("/api/laws/2770").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.kind").value("INSTRUCTION"))
                .andExpect(jsonPath("$.data.instructionType").value("고시"))
                .andExpect(jsonPath("$.data.ruleNumber").value("고용노동부고시 제73호"))
                .andExpect(jsonPath("$.data.attachments[0].format").value("HWPX"))
                .andExpect(jsonPath("$.data.contentDate").value("2026-11-04T00:00:00+09:00"))
                .andExpect(jsonPath("$.data.domains").doesNotExist()); // 명세에서 지운 필드
    }
}
