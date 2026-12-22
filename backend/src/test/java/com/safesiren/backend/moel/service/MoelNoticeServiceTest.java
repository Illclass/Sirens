package com.safesiren.backend.moel.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.service.AttachmentReader;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.moel.dto.MoelNoticeDetailResponse;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** CONTENT-05 서비스 단위 테스트: 첫 원문 값, 빈 문자열 → null, 첨부파일, 404 */
@ExtendWith(MockitoExtension.class)
class MoelNoticeServiceTest {

    private static final Long ID = 702L;

    @Mock private ContentDocumentRepository contentDocumentRepository;
    @Mock private AttachmentReader attachmentReader;

    @InjectMocks private MoelNoticeService moelNoticeService;

    @Test
    void 첫_원문의_본문_요약_주소와_첨부파일을_줌() {
        givenRows(row(8001L, "본문", "요약"), row(8002L, "두 번째 원문", "다른 요약"));
        AttachmentItem file = new AttachmentItem("보고서.pdf", "PDF", "https://s3/a.pdf");
        given(attachmentReader.read(ID)).willReturn(List.of(file));

        MoelNoticeDetailResponse res = moelNoticeService.getMoelNotice(ID);

        assertThat(res.bodyText()).isEqualTo("본문"); // 첫 번째 원문
        assertThat(res.summary()).isEqualTo("요약");
        assertThat(res.sourceUrl()).isEqualTo("https://www.moel.go.kr/8001");
        assertThat(res.attachments()).containsExactly(file);
    }

    @Test
    void 본문_요약이_빈_문자열이면_null() {
        givenRows(row(8001L, "", "  "));
        given(attachmentReader.read(ID)).willReturn(List.of());

        MoelNoticeDetailResponse res = moelNoticeService.getMoelNotice(ID);

        assertThat(res.bodyText()).isNull();
        assertThat(res.summary()).isNull();
        assertThat(res.attachments()).isEmpty();
    }

    @Test
    void 고용노동부_소식이_없으면_404() {
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.MOEL)).willReturn(List.of());

        assertThatThrownBy(() -> moelNoticeService.getMoelNotice(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    private void givenRows(ContentSourceRow... rows) {
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.MOEL)).willReturn(List.of(rows));
    }

    private static ContentSourceRow row(Long documentId, String bodyText, String summary) {
        return new ContentSourceRow(ID, "제목", null, null, OffsetDateTime.parse("2026-11-08T14:00:00+09:00"),
                documentId, "산재예방지원과", bodyText, summary, "https://www.moel.go.kr/" + documentId);
    }
}
