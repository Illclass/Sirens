package com.safesiren.backend.global.s3;

import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;

/** S3 파일 내용 내려받기 (메일 첨부용) */
@Service
@RequiredArgsConstructor
public class S3FileService {

    private final S3Client s3Client; // S3Config 에서 만든 클라이언트

    @Value("${cloud.aws.s3.bucket}")
    private String bucket;

    /** 키에 해당하는 파일 내용. 키가 없으면 null (파일이 없거나 권한이 없으면 예외) */
    public byte[] download(String key) {
        if (key == null || key.isBlank()) {
            return null;
        }
        GetObjectRequest request = GetObjectRequest.builder()
                .bucket(bucket)
                .key(key)
                .build();
        return s3Client.getObjectAsBytes(request).asByteArray();
    }
}