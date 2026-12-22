package com.safesiren.backend.notification.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.dto.MailTypeFilter;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import com.safesiren.backend.notification.service.UserMailService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 받은 소식 API (MAIL-01 목록, MAIL-02 상세) */
@RestController
@RequestMapping("/users/me/mails")
@RequiredArgsConstructor
public class UserMailController {

    private final UserMailService userMailService;

    /** MAIL-01: GET /api/users/me/mails?type=ALL&unread=false&page=1&size=20 */
    @GetMapping
    public ResponseEntity<ApiResponse<MailListResponse>> getMyMails(
            @AuthenticationPrincipal Long userId,
            @RequestParam(defaultValue = "ALL") MailTypeFilter type, // ALL / DAILY / CUSTOM, 그 외 400
            @RequestParam(defaultValue = "false") boolean unread, // 형식이 틀리면 400
            @RequestParam(defaultValue = "1") @Min(1) int page, // 0 이하 400
            @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) { // 1~100 밖이면 400
        return ResponseEntity.ok(ApiResponse.of(userMailService.getMyMails(userId, type, unread, page, size)));
    }

    /** MAIL-02: GET /api/users/me/mails/{notificationId} */
    @GetMapping("/{notificationId}")
    public ResponseEntity<ApiResponse<MailDetailResponse>> getMyMailDetail(
            @AuthenticationPrincipal Long userId,
            @PathVariable Long notificationId) {
        return ResponseEntity.ok(ApiResponse.of(userMailService.getMyMailDetail(userId, notificationId)));
    }
}