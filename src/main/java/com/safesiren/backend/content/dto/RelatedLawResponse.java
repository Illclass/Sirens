package com.safesiren.backend.content.dto;

/** CONTENT-06 연관 법령 응답 한 줄 */
public record RelatedLawResponse(
        String articleTitle, // 화면에 그대로 표시할 문장 (서버가 만듦)
        String content, // 조문 내용 (없으면 null)
        String sourceUrl // 법령 원문 링크
) {

    public static RelatedLawResponse from(RelatedLawRow row, String sourceUrl) {
        return new RelatedLawResponse(
                buildTitle(row.lawName(), row.articleNumber(), row.articleTitle()),
                row.content(),
                sourceUrl);
    }

    /**
     * 명세 규칙: 법령이름 + " " + 조번호 + " (" + 조제목 + ")"
     * - 조제목이 없으면 괄호 없이: "산업안전보건법 제38조"
     * - 조번호가 없으면 그 조각만 빼고: "산업안전보건법 (안전조치)"
     */
    private static String buildTitle(String lawName, String articleNumber, String articleTitle) {
        StringBuilder sb = new StringBuilder(lawName); // law_name 은 NOT NULL
        if (articleNumber != null && !articleNumber.isBlank()) {
            sb.append(' ').append(articleNumber);
        }
        if (articleTitle != null && !articleTitle.isBlank()) {
            sb.append(" (").append(articleTitle).append(')');
        }
        return sb.toString();
    }
}
