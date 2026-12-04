package com.safesiren.backend.moel.controller;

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
import com.safesiren.backend.moel.dto.MoelNoticeDetailResponse;
import com.safesiren.backend.moel.service.MoelNoticeService;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/** CONTENT-05 컨트롤러 테스트: 401, 404, 응답 JSON 모양(departmentName·domains 없음) */
@WebMvcTest(MoelNoticeController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class MoelNoticeControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private MoelNoticeService moelNoticeService;
    @MockBean private JwtProvider jwtProvider;
    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get("/api/moel-notices/702"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
    }

    @Test
    void 없는_소식이면_404() throws Exception {
        given(moelNoticeService.getMoelNotice(9999L)).willThrow(new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        mockMvc.perform(get("/api/moel-notices/9999").with(user("1").roles("USER")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("COMMON_NOT_FOUND"));
    }

    @Test
    void 명세의_필드로_내려가고_departmentName_domains_는_없음() throws Exception {
        given(moelNoticeService.getMoelNotice(702L)).willReturn(new MoelNoticeDetailResponse(
                702L, "제목", null, OffsetDateTime.parse("2026-11-08T14:00:00+09:00"),
                "본문", "요약", "https://www.moel.go.kr/1",
                List.of(new AttachmentItem("보고서.pdf", "PDF", "https://s3/a.pdf"))));

        mockMvc.perform(get("/api/moel-notices/702").with(user("1").roles("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.contentDate").value("2026-11-08T14:00:00+09:00"))
                .andExpect(jsonPath("$.data.attachments[0].format").value("PDF"))
                .andExpect(jsonPath("$.data.departmentName").doesNotExist()) // 명세에서 지운 필드
                .andExpect(jsonPath("$.data.domains").doesNotExist());
    }
}
