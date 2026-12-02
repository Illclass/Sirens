package com.safesiren.backend.news.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;

import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.news.dto.NewsDetailResponse;
import com.safesiren.backend.source.dto.NewsSourceMeta;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** CONTENT-03 서비스 단위 테스트: 공공누리 전문·출처, 일반 기사 요약, 요약 대체, 404 */
@ExtendWith(MockitoExtension.class)
class NewsServiceTest {

    private static final Long ID = 601L;
    private static final Long DOC_ID = 7001L;

    @Mock private ContentDocumentRepository contentDocumentRepository;
    @Mock private SourceDocumentRepository sourceDocumentRepository;

    @InjectMocks private NewsService newsService;

    @Test
    void 공공누리_제1유형이면_전문과_출처_문구를_줌() {
        givenRow("요약", "미리보기");
        given(sourceDocumentRepository.findNewsSourceMeta(DOC_ID))
                .willReturn(Optional.of(meta("KOGL-1", "대한민국 정책브리핑")));

        NewsDetailResponse res = newsService.getNews(ID);

        assertThat(res.bodyText()).isEqualTo("기사 전문");
        assertThat(res.licenseNote()).isEqualTo("출처 · 대한민국 정책브리핑 (공공누리 제1유형)");
        assertThat(res.summary()).isEqualTo("요약");
        assertThat(res.sourceUrl()).isEqualTo("https://www.korea.kr/news/1");
    }

    @Test
    void 공공누리가_아니면_전문_없이_요약만() {
        givenRow("요약", "미리보기");
        given(sourceDocumentRepository.findNewsSourceMeta(DOC_ID)).willReturn(Optional.of(meta(null, "NAVER")));

        NewsDetailResponse res = newsService.getNews(ID);

        assertThat(res.bodyText()).isNull();
        assertThat(res.licenseNote()).isNull();
        assertThat(res.summary()).isEqualTo("요약");
    }

    @Test
    void 원문_요약이_비면_미리보기로_대신함() {
        givenRow(" ", "미리보기");
        given(sourceDocumentRepository.findNewsSourceMeta(DOC_ID)).willReturn(Optional.empty());

        assertThat(newsService.getNews(ID).summary()).isEqualTo("미리보기");
    }

    @Test
    void 뉴스가_없으면_404() {
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.NEWS)).willReturn(List.of());

        assertThatThrownBy(() -> newsService.getNews(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    private void givenRow(String summary, String preview) {
        ContentSourceRow row = new ContentSourceRow(ID, "제목", null, preview,
                OffsetDateTime.parse("2026-11-09T08:15:00+09:00"), DOC_ID, "언론사", "기사 전문", summary,
                "https://www.korea.kr/news/1");
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.NEWS)).willReturn(List.of(row));
    }

    /** 네이티브 쿼리 결과(인터페이스) 대신 쓰는 가짜 값 */
    private static NewsSourceMeta meta(String license, String organization) {
        return new NewsSourceMeta() {
            @Override
            public String getLicense() {
                return license;
            }

            @Override
            public String getOrganization() {
                return organization;
            }
        };
    }
}
