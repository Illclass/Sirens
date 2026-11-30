package com.safesiren.backend.global.s3;

import java.time.Duration;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.s3.presigner.model.GetObjectPresignRequest;

/**
 * DB에 저장된 S3 키로 presigned GET URL(10분)을 만든다.
 * - presignGet: 일반 조회 (프로필·사이렌 사진)
 * - presignPdfView: PDF 화면 보기 (iframe 에서 바로 열림)
 * - presignDownload: 누르면 바로 다운로드
 */
@Service // 스프링이 이 클래스를 만들어 보관 → 다른 클래스에서 받아 쓸 수 있음
@RequiredArgsConstructor // final 필드(s3Presigner)를 자동으로 넣어주는 생성자를 Lombok이 만들어 줌
public class S3UrlService {

    // 임시 주소 유효시간 (명세: 10분)
    private static final Duration GET_URL_TTL = Duration.ofMinutes(10);

    // S3Config에서 만든 도구를 스프링이 자동으로 넣어줌
    private final S3Presigner s3Presigner;

    // application.yml의 cloud.aws.s3.bucket 값 (= 환경변수 S3_BUCKET)
    @Value("${cloud.aws.s3.bucket}")
    private String bucket;

    /** 일반 조회용 10분 링크. 키가 없으면 null (화면은 이름 첫 글자 표시) */
    public String presignGet(String key) {
        // 사진이 없는 사람은 서명하지 않고 null 반환 → AWS 설정 없어도 에러 안 남
        if (key == null || key.isBlank()) {
            return null;
        }
        return presign(GetObjectRequest.builder()
                .bucket(bucket)
                .key(key)
                .build());
    }

    /**
     * PDF 보기용 10분 링크: 화면(iframe)에서 바로 열리게 형식과 열기 방식을 지정
     * - 업로드할 때 Content-Type 이 application/pdf 가 아니면 브라우저가 다운로드해 버려서, 링크에서 강제
     */
    public String presignPdfView(String key) {
        if (key == null || key.isBlank()) {
            return null;
        }
        return presign(GetObjectRequest.builder()
                .bucket(bucket)
                .key(key)
                .responseContentType("application/pdf")
                .responseContentDisposition("inline")
                .build());
    }

    /**
     * 다운로드용 10분 링크: 브라우저에서 열지 않고 바로 저장되게 (Content-Disposition: attachment)
     * - S3 는 다른 도메인이라 프론트의 download 속성이 무시됨 → 링크에 옵션을 넣어야 함
     * - fileName 은 영문만 (메일 첨부 이름과 같은 규칙). 키가 없으면 null
     */
    public String presignDownload(String key, String fileName) {
        if (key == null || key.isBlank()) {
            return null;
        }
        return presign(GetObjectRequest.builder()
                .bucket(bucket)
                .key(key)
                .responseContentDisposition("attachment; filename=\"" + fileName + "\"")
                .build());
    }

    /** 요청서에 10분 서명을 붙인 주소 (AWS 에 접속하지 않고 서버가 직접 계산) */
    private String presign(GetObjectRequest getObject) {
        GetObjectPresignRequest presignRequest = GetObjectPresignRequest.builder()
                .signatureDuration(GET_URL_TTL)
                .getObjectRequest(getObject)
                .build();
        return s3Presigner.presignGetObject(presignRequest).url().toString();
    }
}