package com.safesiren.backend.global.exception;

import java.util.List;

public record ErrorResponse(ErrorBody error) {

    public record ErrorBody(String code, String message, List<FieldError> fieldErrors) {
    }

    public record FieldError(String field, String reason) {
    }

    public static ErrorResponse of(ErrorCode code) {
        return new ErrorResponse(new ErrorBody(code.name(), code.getMessage(), List.of()));
    }

    public static ErrorResponse of(ErrorCode code, List<FieldError> fieldErrors) {
        return new ErrorResponse(new ErrorBody(code.name(), code.getMessage(), fieldErrors));
    }
}
