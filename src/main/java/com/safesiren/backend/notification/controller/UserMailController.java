package com.safesiren.backend.notification.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.notification.dto.MailBatchUpdateRequest;
import com.safesiren.backend.notification.dto.MailDetailResponse;
import com.safesiren.backend.notification.dto.MailListResponse;
import com.safesiren.backend.notification.service.UserMailService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 받은 소식(메일함) API (MAIL-01 ~ MAIL-03) */
@RestController
@RequestMapping("/users/me/mails")
@RequiredArgsConstructor
public class UserMailController {

    private final UserMailService userMailService;

    /** MAIL-01: 받은 메일 목록 조회 (GET /api/users/me/mails) */
    @GetMapping
    public ResponseEntity<ApiResponse<MailListResponse>> getMyMails(
            @AuthenticationPrincipal Long userId,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        return ResponseEntity.ok(ApiResponse.of(userMailService.getMyMails(userId, page, size)));
    }

    /** MAIL-02: 받은 메일 상세 조회 (GET /api/users/me/mails/{notificationId}) */
    @GetMapping("/{notificationId}")
    public ResponseEntity<ApiResponse<MailDetailResponse>> getMyMailDetail(
            @AuthenticationPrincipal Long userId,
            @PathVariable Long notificationId) {
        return ResponseEntity.ok(ApiResponse.of(userMailService.getMyMailDetail(userId, notificationId)));
    }

    /** MAIL-03: 받은 소식 일괄 처리 (PATCH /api/users/me/mails) */
    @PatchMapping
    public ResponseEntity<Void> updateMyMails(
            @AuthenticationPrincipal Long userId,
            @Valid @RequestBody MailBatchUpdateRequest req) {
        userMailService.updateMyMails(userId, req);
        return ResponseEntity.noContent().build();
    }
}