package com.safesiren.backend.law.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.dto.ContentSourceRow;
import com.safesiren.backend.content.entity.ContentType;
import com.safesiren.backend.content.repository.ContentDocumentRepository;
import com.safesiren.backend.content.service.AttachmentReader;
import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.law.dto.LawDetailResponse;
import com.safesiren.backend.law.entity.LegalNotice;
import com.safesiren.backend.law.entity.LegalPublicationItem;
import com.safesiren.backend.law.repository.LegalNoticeRepository;
import com.safesiren.backend.law.repository.LegalPublicationItemRepository;
import com.safesiren.backend.source.dto.InstructionSourceMeta;
import com.safesiren.backend.source.repository.SourceDocumentRepository;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** CONTENT-04 서비스 단위 테스트: kind 판단 순서와 INSTRUCTION 응답 */
@ExtendWith(MockitoExtension.class)
class LawDetailServiceTest {

    private static final Long ID = 2770L;
    private static final Long DOC_ID = 5001L;

    @Mock private ContentDocumentRepository contentDocumentRepository;
    @Mock private LegalNoticeRepository legalNoticeRepository;
    @Mock private LegalPublicationItemRepository legalPublicationItemRepository;
    @Mock private SourceDocumentRepository sourceDocumentRepository;
    @Mock private AttachmentReader attachmentReader;

    @InjectMocks private LawDetailService lawDetailService;

    // ===== 404 =====

    @Test
    void 소식이_없거나_LAW_가_아니면_404() {
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.LAW)).willReturn(List.of());

        assertNotFound();
    }

    @Test
    void 세_종류_어디에도_없으면_404() {
        givenRow(DOC_ID);
        givenNotNoticeNorPublication();
        given(sourceDocumentRepository.findInstructionMeta(DOC_ID)).willReturn(Optional.empty()); // law_instruction 아님

        assertNotFound();
    }

    @Test
    void 원문이_없으면_훈령_조회_없이_404() {
        givenRow(null); // 원문 칸이 null 인 한 줄
        givenNotNoticeNorPublication();

        assertNotFound();
        verify(sourceDocumentRepository, never()).findInstructionMeta(any());
    }

    // ===== 우선순위 =====

    @Test
    void legal_notices_에_있으면_NOTICE_이고_훈령은_조회하지_않음() {
        givenRow(DOC_ID);
        given(legalNoticeRepository.findById(ID)).willReturn(Optional.of(mock(LegalNotice.class)));

        LawDetailResponse res = lawDetailService.getLaw(ID);

        assertThat(res).isInstanceOf(LawDetailResponse.Notice.class);
        assertThat(((LawDetailResponse.Notice) res).kind()).isEqualTo("NOTICE");
        verify(sourceDocumentRepository, never()).findInstructionMeta(any());
    }

    @Test
    void 공포_항목이_있으면_PUBLICATION_이고_훈령은_조회하지_않음() {
        givenRow(DOC_ID);
        given(legalNoticeRepository.findById(ID)).willReturn(Optional.empty());
        given(legalPublicationItemRepository.findByContentIdOrderByItemOrderAsc(ID))
                .willReturn(List.of(mock(LegalPublicationItem.class)));

        LawDetailResponse res = lawDetailService.getLaw(ID);

        assertThat(res).isInstanceOf(LawDetailResponse.Publication.class);
        assertThat(((LawDetailResponse.Publication) res).items()).hasSize(1);
        verify(sourceDocumentRepository, never()).findInstructionMeta(any());
    }

    // ===== INSTRUCTION =====

    @Test
    void 훈령_예규_고시면_INSTRUCTION_으로_원문_정보와_첨부를_담음() {
        givenRow(DOC_ID);
        givenNotNoticeNorPublication();
        given(sourceDocumentRepository.findInstructionMeta(DOC_ID)).willReturn(Optional.of(meta("고시", "고용노동부고시 제73호")));
        List<AttachmentItem> files = List.of(new AttachmentItem("전문.hwpx", "HWPX", "https://www.moel.go.kr/file"));
        given(attachmentReader.read(ID)).willReturn(files);

        LawDetailResponse.Instruction res = (LawDetailResponse.Instruction) lawDetailService.getLaw(ID);

        assertThat(res.kind()).isEqualTo("INSTRUCTION");
        assertThat(res.instructionType()).isEqualTo("고시");
        assertThat(res.ruleNumber()).isEqualTo("고용노동부고시 제73호");
        assertThat(res.departmentName()).isEqualTo("산재예방지원과");
        assertThat(res.bodyText()).isEqualTo("본문");
        assertThat(res.attachments()).isEqualTo(files);
        assertThat(res.sourceUrl()).isEqualTo("https://www.moel.go.kr/view");
    }

    @Test
    void 발령번호가_빈_값이면_null() {
        givenRow(DOC_ID);
        givenNotNoticeNorPublication();
        given(sourceDocumentRepository.findInstructionMeta(DOC_ID)).willReturn(Optional.of(meta("훈령", " ")));
        given(attachmentReader.read(ID)).willReturn(List.of());

        LawDetailResponse.Instruction res = (LawDetailResponse.Instruction) lawDetailService.getLaw(ID);

        assertThat(res.ruleNumber()).isNull();
        assertThat(res.attachments()).isEmpty();
    }

    @Test
    void 발령번호가_null_이면_null() {
        // 실제 DB 에 발령번호(rule_number)가 아예 없는 고시 1건이 있음
        givenRow(DOC_ID);
        givenNotNoticeNorPublication();
        given(sourceDocumentRepository.findInstructionMeta(DOC_ID)).willReturn(Optional.of(meta("고시", null)));
        given(attachmentReader.read(ID)).willReturn(List.of());

        LawDetailResponse.Instruction res = (LawDetailResponse.Instruction) lawDetailService.getLaw(ID);

        assertThat(res.ruleNumber()).isNull();
        assertThat(res.instructionType()).isEqualTo("고시"); // 다른 값은 그대로
    }

    // ===== 도우미 =====

    /** 소식 + 첫 원문 한 줄 (docId 가 null 이면 원문 없음) */
    private void givenRow(Long docId) {
        ContentSourceRow row = new ContentSourceRow(ID, "사업장 위험성평가에 관한 지침 전부개정", null, null,
                OffsetDateTime.parse("2026-11-04T00:00:00+09:00"),
                docId,
                docId == null ? null : "산재예방지원과",
                docId == null ? null : "본문",
                null,
                docId == null ? null : "https://www.moel.go.kr/view");
        given(contentDocumentRepository.findWithDocuments(ID, ContentType.LAW)).willReturn(List.of(row));
    }

    private void givenNotNoticeNorPublication() {
        given(legalNoticeRepository.findById(ID)).willReturn(Optional.empty());
        given(legalPublicationItemRepository.findByContentIdOrderByItemOrderAsc(ID)).willReturn(List.of());
    }

    private void assertNotFound() {
        assertThatThrownBy(() -> lawDetailService.getLaw(ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.COMMON_NOT_FOUND);
    }

    private static InstructionSourceMeta meta(String category, String ruleNumber) {
        return new InstructionSourceMeta() {
            public Long getDocumentId() { return DOC_ID; }
            public String getSourceCategory() { return category; }
            public String getRuleNumber() { return ruleNumber; }
        };
    }
}
