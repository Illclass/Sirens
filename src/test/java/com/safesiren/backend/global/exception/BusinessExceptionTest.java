package com.safesiren.backend.global.exception;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * BusinessException 의 fieldErrors 방어 동작
 * - null 을 넘겨도 빈 목록
 * - 넘긴 목록을 복사해 보관 (나중에 바뀌어도 그대로, 밖에서 수정 불가)
 */
class BusinessExceptionTest {

    @Test
    void fieldErrors_없이_만들면_빈_목록() {
        BusinessException e = new BusinessException(ErrorCode.COMMON_NOT_FOUND);

        assertThat(e.getFieldErrors()).isEmpty();
    }

    @Test
    void fieldErrors_에_null_을_넘겨도_빈_목록() {
        BusinessException e = new BusinessException(ErrorCode.COMMON_VALIDATION, null);

        assertThat(e.getFieldErrors()).isNotNull().isEmpty();
    }

    @Test
    void 넘긴_목록을_나중에_바꿔도_예외_안의_값은_그대로() {
        List<ErrorResponse.FieldError> list = new ArrayList<>();
        list.add(new ErrorResponse.FieldError("from", "시작일이 종료일보다 늦습니다."));

        BusinessException e = new BusinessException(ErrorCode.COMMON_VALIDATION, list);
        list.add(new ErrorResponse.FieldError("to", "추가"));

        assertThat(e.getFieldErrors()).extracting(ErrorResponse.FieldError::field).containsExactly("from");
    }

    @Test
    void 예외_안의_fieldErrors_는_바꿀_수_없음() {
        BusinessException e = new BusinessException(ErrorCode.COMMON_VALIDATION,
                List.of(new ErrorResponse.FieldError("from", "시작일이 종료일보다 늦습니다.")));

        assertThatThrownBy(() -> e.getFieldErrors().add(new ErrorResponse.FieldError("x", "y")))
                .isInstanceOf(UnsupportedOperationException.class);
    }
}
