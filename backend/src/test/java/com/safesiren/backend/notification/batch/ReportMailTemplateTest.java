package com.safesiren.backend.notification.batch;

import static org.assertj.core.api.Assertions.assertThat;

import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ReportMailTemplateTest {

    /** 링크 주소만 바꿔 가며 템플릿을 만든다 (나머지 설정값은 링크와 상관없음) */
    private ReportMailTemplate template(String baseUrl) {
        MailBatchProperties properties =
                new MailBatchProperties("Asia/Seoul", 60, 50, 4, List.of(5, 15, 60), 15, baseUrl);
        return new ReportMailTemplate(properties);
    }

    private ReportMailTarget target(Long notificationId, String summary) {
        return new ReportMailTarget(
                notificationId, "user@sirens.example", 10L, ReportType.DAILY,
                LocalDate.of(2026, 11, 26), null, null, "11월 26일 전체 리포트", summary, null, 0);
    }

    @Test
    @DisplayName("메일 버튼 링크는 {프론트 주소}/#inbox/{notificationId}")
    void inboxLink() {
        assertThat(template("http://localhost:5173").inboxLink(123L))
                .isEqualTo("http://localhost:5173/#inbox/123");
    }

    @Test
    @DisplayName("설정 끝에 / 가 있어도 // 가 생기지 않음")
    void inboxLinkTrailingSlash() {
        assertThat(template("http://localhost:5173/").inboxLink(123L))
                .isEqualTo("http://localhost:5173/#inbox/123");
        assertThat(template("https://sirens.example.com//").inboxLink(7L))
                .isEqualTo("https://sirens.example.com/#inbox/7");
    }

    @Test
    @DisplayName("본문에 받은 소식 링크와 버튼 문구가 들어가고 옛 리포트 주소는 없음")
    void bodyHasInboxLink() {
        String body = template("http://localhost:5173").body(target(123L, "요약"), true);

        assertThat(body)
                .contains("href=\"http://localhost:5173/#inbox/123\"")
                .contains("받은 소식에서 보기")
                .contains("PDF 리포트를 첨부했어요.")
                .doesNotContain("?date=")
                .doesNotContain("/reports")
                .doesNotContain("정보 리포트");
    }

    @Test
    @DisplayName("PDF 없이 보내면 받은 소식에서 확인하라고 안내")
    void bodyWithoutPdf() {
        String body = template("http://localhost:5173").body(target(123L, null), false);

        assertThat(body).contains("PDF는 받은 소식 화면에서 확인할 수 있어요.");
    }
}