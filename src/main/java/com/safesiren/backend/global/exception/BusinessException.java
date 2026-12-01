package com.safesiren.backend.global.exception;

import java.util.List;
import lombok.Getter;

@Getter
public class BusinessException extends RuntimeException {

    private final ErrorCode errorCode;
    private final List<ErrorResponse.FieldError> fieldErrors; // 어떤 값이 왜 틀렸는지 (없으면 빈 목록)

    public BusinessException(ErrorCode errorCode) {
        this(errorCode, List.of());
    }

    /** 검증 실패처럼 틀린 칸을 함께 알려 줄 때 (예: from 이 to 보다 늦음). null 이면 빈 목록, 넘긴 목록은 복사해서 보관 */
    public BusinessException(ErrorCode errorCode, List<ErrorResponse.FieldError> fieldErrors) {
        super(errorCode.getMessage());
        this.errorCode = errorCode;
        this.fieldErrors = fieldErrors == null ? List.of() : List.copyOf(fieldErrors); // null·나중 변경 방어
    }
}
