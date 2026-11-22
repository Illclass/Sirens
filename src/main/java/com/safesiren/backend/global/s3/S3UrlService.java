package com.safesiren.backend.global.s3;

import java.time.Duration;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.s3.presigner.model.GetObjectPresignRequest;

/** DB에 저장된 S3 키로 조회용 presigned GET URL(10분)을 만든다. */
@Service // 스프링이 이 클래스를 만들어 보관 → 다른 클래스에서 받아 쓸 수 있음
@RequiredArgsConstructor // final 필드(s3Presigner)를 자동으로 넣어주는 생성자를 Lombok이 만들어 줌
public class S3UrlService {

    // 임시 주소 유효시간 (명세: 10분)
    private static final Duration GET_URL_TTL = Duration.ofMinutes(10);

    // 1번 S3Config에서 만든 도구를 스프링이 자동으로 넣어줌
    private final S3Presigner s3Presigner;

    // application.yml의 cloud.aws.s3.bucket 값 (= 환경변수 S3_BUCKET)
    @Value("${cloud.aws.s3.bucket}")
    private String bucket;

    /** 키가 없으면 null (화면은 이름 첫 글자 표시) */
    public String presignGet(String key) {
        // 사진이 없는 사람은 서명하지 않고 null 반환 → AWS 설정 없어도 에러 안 남
        if (key == null || key.isBlank()) {
            return null;
        }
        // "어느 버킷의 어느 파일을 보겠다"는 요청서
        GetObjectRequest getObject = GetObjectRequest.builder()
                .bucket(bucket)
                .key(key)
                .build();
        // "그 요청을 10분 동안 허락하는 서명을 붙여 달라"
        GetObjectPresignRequest presignRequest = GetObjectPresignRequest.builder()
                .signatureDuration(GET_URL_TTL)
                .getObjectRequest(getObject)
                .build();
        // 서명된 주소를 문자열로 반환 (AWS에 접속하지 않고 서버가 직접 계산)
        return s3Presigner.presignGetObject(presignRequest).url().toString();
    }
}
