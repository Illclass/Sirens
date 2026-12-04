package com.safesiren.backend.global.exception;

import java.util.List;
import java.util.Set;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.http.HttpMethod;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import org.springframework.web.bind.MissingServletRequestParameterException;


/** 전역 예외 처리: 예외를 공통 에러 응답(ErrorResponse)으로 변환 */
@Slf4j
@RestControllerAdvice
public class GlobalExceptionHandler {

    /** 직접 던진 BusinessException → ErrorCode에 정한 상태코드 (401, 403, 404 등) */
    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<ErrorResponse> handleBusiness(BusinessException e) {
        ErrorCode code = e.getErrorCode();
        if (e.getFieldErrors().isEmpty()) {
            log.warn("[{}] {}", code.name(), code.getMessage());
        } else { // 검증 실패면 어떤 칸이 왜 틀렸는지도 남김 (다른 검증 처리기와 같게)
            log.warn("[{}] {} {}", code.name(), code.getMessage(), e.getFieldErrors());
        }
        return ResponseEntity.status(code.getStatus()).body(ErrorResponse.of(code, e.getFieldErrors()));
    }

    /** 요청 본문(JSON) @Valid 검증 실패 → 400 (예: email 빈 값) */
    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<ErrorResponse> handleValidation(MethodArgumentNotValidException e) {
        List<ErrorResponse.FieldError> fields = e.getBindingResult().getFieldErrors().stream()
                .map(f -> new ErrorResponse.FieldError(f.getField(), f.getDefaultMessage()))
                .toList();
        log.warn("[COMMON_VALIDATION] {}", fields);
        return ResponseEntity.badRequest().body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION, fields));
    }

    /** 쿼리·경로 값 타입 변환 실패 → 400 (예: ?type=FOO, ?page=abc) */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    public ResponseEntity<ErrorResponse> handleTypeMismatch(MethodArgumentTypeMismatchException e) {
        List<ErrorResponse.FieldError> fields = List.of(
                new ErrorResponse.FieldError(e.getName(), "허용되지 않은 값입니다."));
        log.warn("[COMMON_VALIDATION] {}", fields);
        return ResponseEntity.badRequest().body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION, fields));
    }

    /** 쿼리·경로 값 범위(@Min, @Max) 위반 → 400 (예: ?page=0, ?size=101) */
    @ExceptionHandler(HandlerMethodValidationException.class)
    public ResponseEntity<ErrorResponse> handleMethodValidation(HandlerMethodValidationException e) {
        List<ErrorResponse.FieldError> fields = e.getAllValidationResults().stream()
                .flatMap(r -> r.getResolvableErrors().stream()
                        .map(err -> new ErrorResponse.FieldError(
                                r.getMethodParameter().getParameterName(),
                                err.getDefaultMessage())))
                .toList();
        log.warn("[COMMON_VALIDATION] {}", fields);
        return ResponseEntity.badRequest().body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION, fields));
    }

    /** 없는 URL 요청 → 404 */
    @ExceptionHandler(NoResourceFoundException.class)
    public ResponseEntity<ErrorResponse> handleNoResource(NoResourceFoundException e) {
        return ResponseEntity.status(ErrorCode.COMMON_NOT_FOUND.getStatus())
                .body(ErrorResponse.of(ErrorCode.COMMON_NOT_FOUND));
    }

    /**
     * 지원하지 않는 HTTP 메서드 → 405 (예: GET /api/auth/login)
     * - 이 처리가 없으면 맨 아래 Exception 처리에 걸려 500 으로 나감
     * - 응답 헤더 Allow 에 쓸 수 있는 메서드를 알려 줌 (HTTP 규칙)
     */
    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    public ResponseEntity<ErrorResponse> handleMethodNotSupported(HttpRequestMethodNotSupportedException e) {
        log.warn("[COMMON_METHOD_NOT_ALLOWED] {}", e.getMessage());
        ResponseEntity.BodyBuilder response = ResponseEntity.status(ErrorCode.COMMON_METHOD_NOT_ALLOWED.getStatus());
        Set<HttpMethod> allowed = e.getSupportedHttpMethods();
        if (allowed != null) {
            response.allow(allowed.toArray(HttpMethod[]::new)); // 예: Allow: POST
        }
        return response.body(ErrorResponse.of(ErrorCode.COMMON_METHOD_NOT_ALLOWED));
    }
    
    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<ErrorResponse> handleNotReadable(HttpMessageNotReadableException e) {
        log.warn("[COMMON_VALIDATION] {}", e.getMessage());
        return ResponseEntity.badRequest().body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION));
    }

    /**
     * 위에서 안 잡힌 모든 예외 → 500 (스택트레이스 로그)
     * 단, Spring 이 "요청이 잘못됐다"고 판단한 4xx 예외(415 Content-Type 오류, 406, 필수 헤더 누락 등)는
     * 그 상태코드 그대로 COMMON_VALIDATION 으로 응답한다. (서버 잘못이 아니므로 500·error 로그 아님)
     */
    @ExceptionHandler(Exception.class)
    public ResponseEntity<ErrorResponse> handleEtc(Exception e) {
        if (e instanceof org.springframework.web.ErrorResponse spring && spring.getStatusCode().is4xxClientError()) {
            log.warn("[COMMON_VALIDATION] {} {}", spring.getStatusCode().value(), e.getMessage());
            return ResponseEntity.status(spring.getStatusCode()).body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION));
        }
        log.error("Unhandled exception", e);
        return ResponseEntity.internalServerError().body(ErrorResponse.of(ErrorCode.INTERNAL_SERVER_ERROR));
    }

    /** 필수 쿼리 값 누락 → 400 */
    @ExceptionHandler(MissingServletRequestParameterException.class)
    public ResponseEntity<ErrorResponse> handleMissingParam(MissingServletRequestParameterException e) {
        List<ErrorResponse.FieldError> fields = List.of(
                new ErrorResponse.FieldError(e.getParameterName(), "필수 값입니다.")); // 어떤 값이 빠졌는지 알려 줌
        log.warn("[COMMON_VALIDATION] {}", fields);
        return ResponseEntity.badRequest().body(ErrorResponse.of(ErrorCode.COMMON_VALIDATION, fields));
    }
}
