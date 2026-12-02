package com.safesiren.backend.siren.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import com.safesiren.backend.content.entity.Content;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.siren.dto.SirenDetailResponse;
import com.safesiren.backend.siren.entity.Siren;
import com.safesiren.backend.siren.repository.SirenRepository;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** CONTENT-02 서비스 단위 테스트: 날짜는 content.content_date, 이미지 대체, 빈 값 처리, 404 */
@ExtendWith(MockitoExtension.class)
class SirenServiceTest {

    private static final Long ID = 501L;
    private static final OffsetDateTime CONTENT_DATE = OffsetDateTime.parse("2026-11-09T08:00:00+09:00");

    @Mock private SirenRepository sirenRepository;
    @Mock private S3UrlService s3UrlService;

    @InjectMocks private SirenService sirenService;

    @Test
    void 날짜는_content_의_contentDate_를_씀() {
        Siren siren = givenSiren();
        given(siren.getImageKey()).willReturn("sirens/501.jpg");
        given(s3UrlService.presignGet("sirens/501.jpg")).willReturn("https://s3/sirens/501.jpg?sig");
        given(siren.getPreventionMeasures()).willReturn(List.of("안전방망 설치"));

        SirenDetailResponse res = sirenService.getSiren(ID);

        assertThat(res.contentId()).isEqualTo(ID);
        assertThat(res.title()).isEqualTo("아산 데크플레이트 붕괴 추락");
        assertThat(res.contentDate()).isEqualTo(CONTENT_DATE); // sirens.published_date 가 아님
        assertThat(res.imageUrl()).isEqualTo("https://s3/sirens/501.jpg?sig");
        assertThat(res.preventionMeasures()).containsExactly("안전방망 설치");
    }

    @Test
    void S3_키가_없으면_원본_이미지_주소_대책이_없으면_빈_배열() {
        Siren siren = givenSiren();
        given(siren.getSourceImageUrl()).willReturn("https://portal.kosha.or.kr/poster.jpg");

        SirenDetailResponse res = sirenService.getSiren(ID);

        assertThat(res.imageUrl()).isEqualTo("https://portal.kosha.or.kr/poster.jpg");
        assertThat(res.preventionMeasures()).isEmpty();
        assertThat(res.accidentType()).isNull();
    }

    @Test
    void 사이렌이_없으면_404() {
        given(sirenRepository.findDetailByContentId(ID)).willReturn(Optional.empty());

        assertThatThrownBy(() -> sirenService.getSiren(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    /** 소식(content)이 붙은 사이렌 (이미지·대책·재해유형은 기본값 null) */
    private Siren givenSiren() {
        Content content = mock(Content.class);
        given(content.getId()).willReturn(ID);
        given(content.getTitle()).willReturn("아산 데크플레이트 붕괴 추락");
        given(content.getContentDate()).willReturn(CONTENT_DATE);
        Siren siren = mock(Siren.class);
        given(siren.getContent()).willReturn(content);
        given(sirenRepository.findDetailByContentId(ID)).willReturn(Optional.of(siren));
        return siren;
    }
}
