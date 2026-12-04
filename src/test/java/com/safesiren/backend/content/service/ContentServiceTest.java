package com.safesiren.backend.content.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.safesiren.backend.content.dto.ContentCalendarResponse;
import com.safesiren.backend.content.dto.ContentListItem;
import com.safesiren.backend.content.dto.ContentListResponse;
import com.safesiren.backend.content.dto.ContentListRow;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.content.repository.ContentRepository.CalendarCountRow;
import com.safesiren.backend.content.repository.ContentRepository.TypeCountRow;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.exception.ErrorResponse;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.PageRequest;

/**
 * CONTENT-01 서비스 단위 테스트 (Spring·DB 없이 Mockito 로만)
 * - Repository 는 가짜(Mock)로 바꾸고, Service 가 "어떤 값을 넘기는지"와 "결과를 어떻게 바꾸는지"만 검사
 * - 쿼리 자체는 H2 에서 못 돌려서 로컬 PostgreSQL 로 따로 확인
 */
@ExtendWith(MockitoExtension.class)
class ContentServiceTest {

    @Mock
    private ContentRepository contentRepository; // 가짜 Repository

    @InjectMocks
    private ContentService contentService; // 가짜 Repository 를 넣은 진짜 Service

    // ===== 날짜 → 한국 시간 하루 범위 =====

    @Test
    void date_가_있으면_그날_한국시간_0시부터_다음날_0시까지로_목록과_건수를_조회() {
        givenEmptyResult();

        contentService.getContents(null, null, LocalDate.of(2026, 10, 7), null, null, 1, 10);

        // 목록 쿼리와 건수 쿼리에 "같은" 범위가 넘어갔는지
        verify(contentRepository).search(isNull(), isNull(),
                eq("2026-10-07T00:00+09:00"), eq("2026-10-08T00:00+09:00"), eq(PageRequest.of(0, 10)));
        verify(contentRepository).countByType(isNull(),
                eq("2026-10-07T00:00+09:00"), eq("2026-10-08T00:00+09:00"));
    }

    @Test
    void 월말이면_끝은_다음달_1일_0시() {
        givenEmptyResult();

        contentService.getContents(null, null, LocalDate.of(2026, 11, 30), null, null, 1, 10);

        verify(contentRepository).countByType(isNull(),
                eq("2026-11-30T00:00+09:00"), eq("2026-12-01T00:00+09:00"));
    }

    @Test
    void 연말이면_끝은_다음해_1월_1일_0시() {
        givenEmptyResult();

        contentService.getContents(null, null, LocalDate.of(2026, 12, 31), null, null, 1, 10);

        verify(contentRepository).countByType(isNull(),
                eq("2026-12-31T00:00+09:00"), eq("2027-01-01T00:00+09:00"));
    }

    @Test
    void date_가_없으면_범위를_null_로_넘겨_전체_기간_조회() {
        givenEmptyResult();

        contentService.getContents(null, null, null, null, null, 1, 10);

        verify(contentRepository).search(isNull(), isNull(), isNull(), isNull(), any());
        verify(contentRepository).countByType(isNull(), isNull(), isNull());
    }

    @Test
    void 페이지는_1부터_받아서_Spring_의_0부터로_바꿔_넘김() {
        givenEmptyResult();

        contentService.getContents(null, null, null, null, null, 2, 100);

        verify(contentRepository).search(any(), any(), any(), any(), eq(PageRequest.of(1, 100)));
    }

    // ===== 기간 from·to (아카이빙) =====

    @Test
    void from_to_가_있으면_시작일_0시부터_종료일_다음날_0시까지로_목록과_건수를_조회() {
        givenEmptyResult();

        contentService.getContents(null, null, null, LocalDate.of(2026, 11, 1), LocalDate.of(2026, 11, 30), 1, 10);

        verify(contentRepository).search(isNull(), isNull(),
                eq("2026-11-01T00:00+09:00"), eq("2026-12-01T00:00+09:00"), eq(PageRequest.of(0, 10)));
        verify(contentRepository).countByType(isNull(),
                eq("2026-11-01T00:00+09:00"), eq("2026-12-01T00:00+09:00"));
    }

    @Test
    void from_만_있으면_끝은_제한_없음() {
        givenEmptyResult();

        contentService.getContents(null, null, null, LocalDate.of(2026, 11, 1), null, 1, 10);

        verify(contentRepository).countByType(isNull(), eq("2026-11-01T00:00+09:00"), isNull());
    }

    @Test
    void to_만_있으면_시작은_제한_없음() {
        givenEmptyResult();

        contentService.getContents(null, null, null, null, LocalDate.of(2026, 10, 31), 1, 10);

        verify(contentRepository).countByType(isNull(), isNull(), eq("2026-11-01T00:00+09:00"));
    }

    @Test
    void from_과_to_가_같은_날이면_그날_하루() {
        givenEmptyResult();

        contentService.getContents(null, null, null, LocalDate.of(2026, 10, 7), LocalDate.of(2026, 10, 7), 1, 10);

        verify(contentRepository).countByType(isNull(),
                eq("2026-10-07T00:00+09:00"), eq("2026-10-08T00:00+09:00"));
    }

    @Test
    void from_이_to_보다_늦으면_400_fieldErrors_from() {
        assertThatThrownBy(() -> contentService.getContents(null, null, null,
                LocalDate.of(2026, 11, 30), LocalDate.of(2026, 11, 1), 1, 10))
                .isInstanceOf(BusinessException.class)
                .satisfies(e -> {
                    BusinessException be = (BusinessException) e;
                    assertThat(be.getErrorCode()).isEqualTo(ErrorCode.COMMON_VALIDATION);
                    assertThat(be.getFieldErrors())
                            .extracting(ErrorResponse.FieldError::field)
                            .containsExactly("from");
                });
        verifyNoInteractions(contentRepository); // 400 이면 DB 까지 안 감
    }

    @Test
    void date_와_from_to_를_함께_보내면_400_fieldErrors_date() {
        assertThatThrownBy(() -> contentService.getContents(null, null, LocalDate.of(2026, 11, 18),
                LocalDate.of(2026, 11, 1), null, 1, 10))
                .isInstanceOf(BusinessException.class)
                .satisfies(e -> assertThat(((BusinessException) e).getFieldErrors())
                        .extracting(ErrorResponse.FieldError::field)
                        .containsExactly("date"));
        verifyNoInteractions(contentRepository);
    }

    // ===== 결과 변환 =====

    @Test
    void 목록_한_줄은_종류를_enum_으로_시각을_한국시간으로_바꿈() {
        // DB 시각 2026-11-17 23:10 (UTC) = 한국 2026-11-18 08:10
        ContentListRow news = row(601L, "NEWS", Instant.parse("2026-11-17T23:10:00Z"));
        ContentListRow siren = row(602L, "SIREN", Instant.parse("2026-11-17T23:00:00Z"));
        given(contentRepository.search(any(), any(), any(), any(), any()))
                .willReturn(new PageImpl<>(List.of(news, siren), PageRequest.of(0, 10), 2));
        given(contentRepository.countByType(any(), any(), any())).willReturn(List.of());

        ContentListResponse res = contentService.getContents(null, null, null, null, null, 1, 10);

        ContentListItem first = res.page().items().get(0);
        assertThat(first.contentId()).isEqualTo(601L);
        assertThat(first.contentType()).isEqualTo(ContentType.NEWS); // 글자 → enum
        assertThat(first.contentDate()).isEqualTo(OffsetDateTime.parse("2026-11-18T08:10:00+09:00")); // +09:00
        assertThat(res.page().items().get(1).contentType()).isEqualTo(ContentType.SIREN);
        assertThat(res.page().totalElements()).isEqualTo(2);
    }

    @Test
    void 탭별_건수는_4종을_항상_포함하고_없는_종류는_0() {
        given(contentRepository.search(any(), any(), any(), any(), any()))
                .willReturn(new PageImpl<>(List.of(), PageRequest.of(0, 10), 0));
        given(contentRepository.countByType(any(), any(), any()))
                .willReturn(List.of(count("NEWS", 5L), count("SIREN", 3L))); // DB 는 있는 종류만 줌

        ContentListResponse res = contentService.getContents(null, null, LocalDate.of(2026, 10, 7), null, null, 1, 10);

        assertThat(res.countByType())
                .containsEntry(ContentType.NEWS, 5L)
                .containsEntry(ContentType.SIREN, 3L)
                .containsEntry(ContentType.LAW, 0L) // 없던 종류는 0
                .containsEntry(ContentType.MOEL, 0L)
                .hasSize(4);
    }

    // ===== CONTENT-08 홈 달력 =====

    @Test
    void 달력은_그달_1일_0시부터_다음달_1일_0시까지_조회_12월은_다음해로() {
        given(contentRepository.countByDayAndType(any(), any())).willReturn(List.of());

        contentService.getCalendar(YearMonth.of(2026, 11));
        contentService.getCalendar(YearMonth.of(2026, 12));

        verify(contentRepository).countByDayAndType("2026-11-01T00:00+09:00", "2026-12-01T00:00+09:00");
        verify(contentRepository).countByDayAndType("2026-12-01T00:00+09:00", "2027-01-01T00:00+09:00");
    }

    @Test
    void 달력은_날짜별로_묶고_4종을_0으로_채우고_합계를_냄() {
        given(contentRepository.countByDayAndType(any(), any())).willReturn(List.of(
                calendarRow("2026-11-26", "MOEL", 2), // 순서가 섞여 와도 날짜순으로
                calendarRow("2026-11-01", "NEWS", 3),
                calendarRow("2026-11-01", "MOEL", 2)));

        ContentCalendarResponse res = contentService.getCalendar(YearMonth.of(2026, 11));

        assertThat(res.month()).isEqualTo("2026-11");
        assertThat(res.total()).isEqualTo(7); // totalByType 합
        assertThat(res.totalByType()).containsExactlyInAnyOrderEntriesOf(Map.of(
                ContentType.NEWS, 3L, ContentType.LAW, 0L, ContentType.MOEL, 4L, ContentType.SIREN, 0L));

        assertThat(res.days()).extracting(ContentCalendarResponse.Day::date)
                .containsExactly(LocalDate.of(2026, 11, 1), LocalDate.of(2026, 11, 26)); // 날짜 오름차순
        ContentCalendarResponse.Day first = res.days().get(0);
        assertThat(first.total()).isEqualTo(5);
        assertThat(first.countByType()).containsExactlyInAnyOrderEntriesOf(Map.of(
                ContentType.NEWS, 3L, ContentType.LAW, 0L, ContentType.MOEL, 2L, ContentType.SIREN, 0L));
    }

    @Test
    void 소식이_없는_달은_days_가_비고_숫자는_모두_0() {
        given(contentRepository.countByDayAndType(any(), any())).willReturn(List.of());

        ContentCalendarResponse res = contentService.getCalendar(YearMonth.of(2030, 1));

        assertThat(res.days()).isEmpty();
        assertThat(res.total()).isZero();
        assertThat(res.totalByType()).containsExactlyInAnyOrderEntriesOf(Map.of(
                ContentType.NEWS, 0L, ContentType.LAW, 0L, ContentType.MOEL, 0L, ContentType.SIREN, 0L));
    }

    // ===== 테스트용 도우미 =====

    /** 목록·건수 둘 다 빈 결과를 돌려주도록 설정 (넘긴 값만 검사할 때 사용) */
    private void givenEmptyResult() {
        given(contentRepository.search(any(), any(), any(), any(), any()))
                .willReturn(new PageImpl<>(List.of(), PageRequest.of(0, 10), 0));
        given(contentRepository.countByType(any(), any(), any())).willReturn(List.of());
    }

    /** 가짜 목록 한 줄 (interface 라서 익명 클래스로 만듦) */
    private static ContentListRow row(Long id, String type, Instant date) {
        return new ContentListRow() {
            public Long getContentId() { return id; }
            public String getContentType() { return type; }
            public String getTitle() { return "제목 " + id; }
            public String getPreview() { return null; }
            public Instant getContentDate() { return date; }
        };
    }

    /** 가짜 건수 한 줄 */
    private static TypeCountRow count(String type, Long count) {
        return new TypeCountRow() {
            public String getType() { return type; }
            public Long getCount() { return count; }
        };
    }

    /** 가짜 달력 한 줄 (날짜·종류·건수) */
    private static CalendarCountRow calendarRow(String day, String type, long count) {
        return new CalendarCountRow() {
            public LocalDate getDay() { return LocalDate.parse(day); }
            public String getType() { return type; }
            public Long getCount() { return count; }
        };
    }

}