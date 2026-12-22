package com.safesiren.backend.notification.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.safesiren.backend.global.config.SecurityConfig;
import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.global.security.AccessTokenChecker;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.service.UserMailService;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.notification.dto.MailTypeFilter;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;

/** MAIL-01·02 컨트롤러 테스트 (웹 계층만) */
@WebMvcTest(UserMailController.class)
@Import(SecurityConfig.class)
@ActiveProfiles("test")
class UserMailControllerTest {

    private static final String URL = "/api/users/me/mails";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private UserMailService userMailService;

    @MockBean
    private JwtProvider jwtProvider;

    @MockBean private AccessTokenChecker accessTokenChecker; // JwtAuthenticationFilter 가 필요로 함

    @Test
    void 토큰이_없으면_401() throws Exception {
        mockMvc.perform(get(URL))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("AUTH_UNAUTHORIZED"));
        mockMvc.perform(get(URL + "/3011"))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(userMailService);
    }

    /**
     * 잘못된 값마다 1번씩 돎: 400 이고 fieldErrors 에 그 파라미터 이름이 담김
     * - type·unread: 변환 실패 (MethodArgumentTypeMismatchException)
     * - page·size: @Min/@Max 위반 (HandlerMethodValidationException)
     */
    @ParameterizedTest
    @CsvSource({ "type, FOO", "type, daily", "unread, abc", "page, 0", "size, 0", "size, 101" })
    void 잘못된_파라미터는_400_이고_fieldErrors_에_이름이_담김(String name, String value) throws Exception {
        mockMvc.perform(get(URL).param(name, value).with(loginAs(7L)))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("COMMON_VALIDATION"))
                .andExpect(jsonPath("$.error.fieldErrors[0].field").value(name));
        verifyNoInteractions(userMailService); // 400 이면 서비스까지 안 감
    }

    @Test
    void 기본값으로_호출하고_JSON_키가_명세와_같음() throws Exception {
        given(userMailService.getMyMails(any(), any(), anyBoolean(), anyInt(), anyInt())).willReturn(listResponse());

        mockMvc.perform(get(URL).with(loginAs(7L)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.items[0].reportType").value("CUSTOM"))
                .andExpect(jsonPath("$.data.items[0].reportDate").value("2026-11-26"))
                .andExpect(jsonPath("$.data.items[0].domain.code").value("M5"))
                .andExpect(jsonPath("$.data.items[0].receivedAt").value("2026-11-26T08:21:12+09:00"))
                .andExpect(jsonPath("$.data.items[0].isRead").value(false))
                .andExpect(jsonPath("$.data.unreadCount").value(1))
                .andExpect(jsonPath("$.data.countByType.DAILY").value(0))
                .andExpect(jsonPath("$.data.countByType.CUSTOM").value(1));

        verify(userMailService).getMyMails(7L, MailTypeFilter.ALL, false, 1, 20); // 기본값
    }

    @Test
    void 상세는_200_이고_report_를_담음() throws Exception {
        given(userMailService.getMyMailDetail(7L, 3011L)).willReturn(new MailDetailResponse(
                3011L, OffsetDateTime.parse("2026-11-26T08:21:12+09:00"), true, report()));

        mockMvc.perform(get(URL + "/3011").with(loginAs(7L)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.notificationId").value(3011))
                .andExpect(jsonPath("$.data.isRead").value(true))
                .andExpect(jsonPath("$.data.report.reportId").value(101))
                .andExpect(jsonPath("$.data.report.domain.name").value("위험성평가·재해 대응"));
    }

    /** 실제 필터처럼 principal 에 userId(Long) 를 넣음 */
    private static RequestPostProcessor loginAs(Long userId) {
        return authentication(new UsernamePasswordAuthenticationToken(
                userId, null, List.of(new SimpleGrantedAuthority("ROLE_USER"))));
    }

    private static MailListResponse listResponse() {
        MailListResponse.Item item = new MailListResponse.Item(3011L, 101L, "CUSTOM", LocalDate.of(2026, 11, 26),
                new ReportDetailResponse.Domain("M5", "위험성평가·재해 대응"), "제목",
                OffsetDateTime.parse("2026-11-26T08:21:12+09:00"), false);
        return new MailListResponse(List.of(item), 1, 20, 1, 1, 1, new MailListResponse.CountByType(0, 1));
    }

    private static ReportDetailResponse report() {
        return new ReportDetailResponse(101L, ReportType.CUSTOM, LocalDate.of(2026, 11, 26),
                new ReportDetailResponse.Domain("M5", "위험성평가·재해 대응"),
                "제목", "요약", List.of(), null, null, null);
    }
}