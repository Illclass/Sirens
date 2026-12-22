package com.safesiren.backend.content.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.lenient;

import com.safesiren.backend.content.dto.AttachmentItem;
import com.safesiren.backend.content.repository.ContentAttachmentRepository;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.source.entity.DocumentAttachment;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** 첨부파일 공통 컴포넌트: S3 있으면 presigned, 없으면 원래 주소 */
@ExtendWith(MockitoExtension.class)
class AttachmentReaderTest {

    @Mock private ContentAttachmentRepository contentAttachmentRepository;
    @Mock private S3UrlService s3UrlService;
    @InjectMocks private AttachmentReader attachmentReader;

    @Test
    void S3_키가_있으면_presigned_주소_없으면_원래_주소() {
        DocumentAttachment inS3 = file("전문.pdf", "s3/key.pdf", "https://origin/a");
        DocumentAttachment notInS3 = file("이유서.hwpx", null, "https://origin/b");
        given(contentAttachmentRepository.findAttachments(1L)).willReturn(List.of(inS3, notInS3));
        given(s3UrlService.presignGet("s3/key.pdf")).willReturn("https://s3/presigned");
        // presignGet(null) 은 따로 설정 안 함 → 가짜 객체라 null 반환 (실제 S3UrlService 도 키가 null 이면 null)

        List<AttachmentItem> res = attachmentReader.read(1L);

        assertThat(res).containsExactly(
                new AttachmentItem("전문.pdf", "PDF", "https://s3/presigned"),
                new AttachmentItem("이유서.hwpx", "HWPX", "https://origin/b"));
    }

    @Test
    void 첨부가_없으면_빈_목록() {
        given(contentAttachmentRepository.findAttachments(1L)).willReturn(List.of());

        assertThat(attachmentReader.read(1L)).isEmpty();
    }

    /**
     * 가짜 첨부파일 (엔티티 생성자가 막혀 있어 Mockito 로 만듦)
     * lenient: 파일에 따라 안 쓰이는 값이 있어도 실패로 보지 않음
     * (S3 키가 있으면 원래 주소는 안 꺼내기 때문)
     */
    private static DocumentAttachment file(String name, String key, String url) {
        DocumentAttachment da = mock(DocumentAttachment.class);
        lenient().when(da.getOriginalFilename()).thenReturn(name);
        lenient().when(da.getStorageKey()).thenReturn(key);
        lenient().when(da.getSourceUrl()).thenReturn(url);
        return da;
    }
}
