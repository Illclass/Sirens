package com.safesiren.backend.user.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.user.dto.MyInfoResponse;
import com.safesiren.backend.user.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 내 정보 API */
@RestController // 이 클래스의 메서드 반환값을 JSON으로 응답
@RequestMapping("/users") // 이 클래스의 주소 앞부분 (WebConfig가 /api를 붙여 /api/users)
@RequiredArgsConstructor
public class UserController {

    private final UserService userService; // 10번

    /** AUTH-04 내 정보 조회: 마이페이지·상단 계정 영역 공용 */
    @GetMapping("/me") // GET /api/users/me
    public ResponseEntity<ApiResponse<MyInfoResponse>> getMe(
            @AuthenticationPrincipal Long userId) { // 토큰 속 로그인 사용자 번호
        // 200 OK + { "data": { ... } }
        return ResponseEntity.ok(ApiResponse.of(userService.getMyInfo(userId)));
    }
}
