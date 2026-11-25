package com.safesiren.backend.content.dto;

import com.safesiren.backend.source.entity.DocumentAttachment;
import java.util.Locale;

/** 첨부파일 응답 한 줄 (상세 공용) */
public record AttachmentItem(
        String filename, // 원래 파일 이름 (없으면 null)
        String format, // 'PDF', 'HWPX' 등 (모르면 null)
        String url // "파일 열기" 주소 (S3 presigned 우선, 없으면 원래 주소)
) {

    /** da: 첨부파일, url: 서비스에서 계산한 열기 주소 */
    public static AttachmentItem of(DocumentAttachment da, String url) {
        return new AttachmentItem(
                da.getOriginalFilename(),
                detectFormat(da.getOriginalFilename(), da.getMimeType()),
                url);
    }

    /** 명세 규칙: 확장자 대문자 → 없으면 mime_type 으로 판단 → 모르면 null */
    private static String detectFormat(String filename, String mimeType) {
        if (filename != null) {
            int dot = filename.lastIndexOf('.');
            if (dot >= 0 && dot < filename.length() - 1) { // '.' 이 있고 뒤에 글자가 있을 때
                return filename.substring(dot + 1).toUpperCase(Locale.ROOT);
            }
        }
        if (mimeType == null) {
            return null;
        }
        return switch (mimeType.toLowerCase(Locale.ROOT)) {
            case "application/pdf" -> "PDF";
            case "application/x-hwp", "application/haansofthwp", "application/vnd.hancom.hwp" -> "HWP";
            case "application/vnd.hancom.hwpx", "application/haansofthwpx" -> "HWPX";
            default -> null;
        };
    }
}