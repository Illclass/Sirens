package com.safesiren.backend.notification.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.util.List;

/** MAIL-03 받은 소식 일괄 처리 요청 */
public record MailBatchUpdateRequest(
        @NotEmpty(message = "처리할 메일 번호를 1개 이상 선택해 주세요.")
        @Size(max = 100, message = "한 번에 최대 100건까지 처리할 수 있습니다.")
        List<@NotNull(message = "메일 번호는 null일 수 없습니다.") Long> notificationIds,

        @NotBlank(message = "action은 필수입니다.")
        @Pattern(regexp = "^(READ|UNREAD|DELETE)$", message = "action은 READ, UNREAD, DELETE 중 하나여야 합니다.")
        String action) {
}