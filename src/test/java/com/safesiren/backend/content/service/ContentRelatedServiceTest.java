package com.safesiren.backend.content.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import com.safesiren.backend.content.dto.RelatedContentResponse;
import com.safesiren.backend.content.dto.RelatedContentRow;
import com.safesiren.backend.content.dto.RelatedLawResponse;
import com.safesiren.backend.content.dto.RelatedLawRow;
import com.safesiren.backend.content.repository.ContentLawArticleRepository;
import com.safesiren.backend.content.repository.ContentRelationRepository;
import com.safesiren.backend.content.repository.ContentRepository;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.source.dto.LawSourceUrl;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** CONTENT-06·07 서비스 단위 테스트: 제목 문장, 원문 링크, 첫 원문만 남기기, 연결 종류, 빈 목록, 404 */
@ExtendWith(MockitoExtension.class)
class ContentRelatedServiceTest {

    private static final Long ID = 501L;

    @Mock private ContentRepository contentRepository;
    @Mock private ContentLawArticleRepository contentLawArticleRepository;
    @Mock private SourceDocumentRepository sourceDocumentRepository;
    @Mock private ContentRelationRepository contentRelationRepository;

    @InjectMocks private ContentRelatedService contentRelatedService;

    // ===== CONTENT-06 연관 법령 =====

    @Test
    void 법령_제목_문장을_만들고_원문_링크를_붙임() {
        given(contentRepository.existsById(ID)).willReturn(true);
        given(contentLawArticleRepository.findRelatedLaws(ID)).willReturn(List.of(
                lawRow("K1", "산업안전보건기준에 관한 규칙", "제42조", "추락의 방지"),
                lawRow("K2", "산업안전보건법", "제38조", null), // 조 제목 없음
                lawRow("K2", "산업안전보건법", null, "안전조치"))); // 조 번호 없음
        given(sourceDocumentRepository.findLawSourceUrls(any())).willReturn(List.of(lawUrl("K1", "https://www.law.go.kr/1")));

        List<RelatedLawResponse> res = contentRelatedService.getRelatedLaws(ID);

        assertThat(res).extracting(RelatedLawResponse::articleTitle).containsExactly(
                "산업안전보건기준에 관한 규칙 제42조 (추락의 방지)",
                "산업안전보건법 제38조",
                "산업안전보건법 (안전조치)");
        assertThat(res.get(0).sourceUrl()).isEqualTo("https://www.law.go.kr/1");
        assertThat(res.get(1).sourceUrl()).isNull(); // 원문이 없는 법령
    }

    @Test
    void 연결된_법령이_없으면_빈_목록이고_원문_조회를_안_함() {
        given(contentRepository.existsById(ID)).willReturn(true);
        given(contentLawArticleRepository.findRelatedLaws(ID)).willReturn(List.of());

        assertThat(contentRelatedService.getRelatedLaws(ID)).isEmpty();
        verify(sourceDocumentRepository, never()).findLawSourceUrls(any());
    }

    @Test
    void 없는_소식이면_법령_404() {
        given(contentRepository.existsById(ID)).willReturn(false);

        assertThatThrownBy(() -> contentRelatedService.getRelatedLaws(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    // ===== CONTENT-07 연관 뉴스 =====

    @Test
    void 같은_뉴스가_원문_수만큼_나오면_첫_줄만_남김() {
        given(contentRepository.existsById(ID)).willReturn(true);
        given(contentRelationRepository.findRelatedNews(ID)).willReturn(List.of(
                newsRow(41L, "첫 뉴스", "https://news/41-a"),
                newsRow(41L, "첫 뉴스", "https://news/41-b"), // 같은 뉴스의 두 번째 원문
                newsRow(42L, "둘째 뉴스", null)));

        List<RelatedContentResponse> res = contentRelatedService.getRelatedContents(ID);

        assertThat(res).extracting(RelatedContentResponse::title).containsExactly("첫 뉴스", "둘째 뉴스");
        assertThat(res.get(0).sourceUrl()).isEqualTo("https://news/41-a");
        assertThat(res.get(1).sourceUrl()).isNull();
    }

    @Test
    void 연결_종류를_그대로_넘겨_판결_기사를_구분할_수_있음() {
        given(contentRepository.existsById(ID)).willReturn(true);
        given(contentRelationRepository.findRelatedNews(ID)).willReturn(List.of(
                newsRow(51L, "대표 기사", "https://news/51", "REPRESENTATIVE_NEWS"),
                newsRow(52L, "1심 징역형 선고", "https://news/52", "VERDICT_NEWS"),
                newsRow(53L, "관련 기사", null, "RELATED_NEWS")));

        List<RelatedContentResponse> res = contentRelatedService.getRelatedContents(ID);

        assertThat(res).extracting(RelatedContentResponse::relationType)
                .containsExactly("REPRESENTATIVE_NEWS", "VERDICT_NEWS", "RELATED_NEWS");
    }

    @Test
    void 없는_소식이면_뉴스_404() {
        given(contentRepository.existsById(ID)).willReturn(false);

        assertThatThrownBy(() -> contentRelatedService.getRelatedContents(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    private static RelatedLawRow lawRow(String lawKey, String lawName, String number, String title) {
        return new RelatedLawRow(lawKey, lawName, number, title, "조문 내용");
    }

    /** 연결 종류를 안 적으면 RELATED_NEWS (기존 테스트용) */
    private static RelatedContentRow newsRow(Long id, String title, String sourceUrl) {
        return newsRow(id, title, sourceUrl, "RELATED_NEWS");
    }

    private static RelatedContentRow newsRow(Long id, String title, String sourceUrl, String relationType) {
        return new RelatedContentRow(id, title, OffsetDateTime.parse("2026-11-09T08:15:00+09:00"), sourceUrl, relationType);
    }

    /** 네이티브 쿼리 결과(인터페이스) 대신 쓰는 가짜 값 */
    private static LawSourceUrl lawUrl(String lawKey, String sourceUrl) {
        return new LawSourceUrl() {
            @Override
            public String getLawKey() {
                return lawKey;
            }

            @Override
            public String getSourceUrl() {
                return sourceUrl;
            }
        };
    }
}
