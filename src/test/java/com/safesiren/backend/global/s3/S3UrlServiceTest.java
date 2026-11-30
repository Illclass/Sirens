package com.safesiren.backend.global.s3;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.springframework.test.util.ReflectionTestUtils;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;

/**
 * S3 임시 링크 테스트
 * presigned URL 은 AWS 에 접속하지 않고 서버가 계산하므로, 가짜 키로 실제 서명 도구를 써서 주소 모양을 확인
 */
class S3UrlServiceTest {

    private static final String PDF_KEY = "reports/2026-11-26-M5.pdf";

    private final S3Presigner presigner = S3Presigner.builder()
            .region(Region.AP_NORTHEAST_2)
            .credentialsProvider(StaticCredentialsProvider.create(AwsBasicCredentials.create("test-key", "test-secret")))
            .build();

    private final S3UrlService s3UrlService = new S3UrlService(presigner);

    @BeforeEach
    void setUp() {
        ReflectionTestUtils.setField(s3UrlService, "bucket", "test-bucket"); // @Value 대신 직접 넣음
    }

    @Test
    void PDF_보기_링크는_PDF_형식으로_화면에서_열기() {
        String url = s3UrlService.presignPdfView(PDF_KEY);

        assertThat(url)
                .contains(PDF_KEY)
                .contains("response-content-type=application%2Fpdf")
                .contains("response-content-disposition=inline");
    }

    @Test
    void 다운로드_링크에는_첨부로_받기_옵션과_파일_이름이_들어감() {
        String url = s3UrlService.presignDownload(PDF_KEY, "SIRENS_report_2026-11-26_M5.pdf");

        assertThat(url)
                .contains(PDF_KEY)
                .contains("response-content-disposition=attachment")
                .contains("SIRENS_report_2026-11-26_M5.pdf");
    }

    @Test
    void 일반_조회_링크에는_옵션이_없음() {
        String url = s3UrlService.presignGet(PDF_KEY);

        assertThat(url).contains(PDF_KEY)
                .doesNotContain("response-content-disposition")
                .doesNotContain("response-content-type");
    }

    @ParameterizedTest
    @NullAndEmptySource
    void 키가_없으면_세_링크_모두_null(String noKey) {
        assertThat(s3UrlService.presignGet(noKey)).isNull();
        assertThat(s3UrlService.presignPdfView(noKey)).isNull();
        assertThat(s3UrlService.presignDownload(noKey, "a.pdf")).isNull();
    }
}