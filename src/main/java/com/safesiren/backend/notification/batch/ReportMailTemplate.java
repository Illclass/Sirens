package com.safesiren.backend.notification.batch;

import com.safesiren.backend.report.entity.ReportType;
import java.time.format.DateTimeFormatter;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.web.util.HtmlUtils;

/** 정기 리포트 메일의 제목·본문·첨부 파일 이름 */
@Component
@RequiredArgsConstructor
public class ReportMailTemplate {

    private static final DateTimeFormatter SUBJECT_DATE = DateTimeFormatter.ofPattern("M월 d일");

    private final MailBatchProperties properties;

    /** 예: [SIRENS] 11월 26일 전체 리포트 / [SIRENS] 11월 26일 위험성평가·재해 대응 분야 리포트 */
    public String subject(ReportMailTarget target) {
        String date = target.reportDate().format(SUBJECT_DATE);
        if (target.reportType() == ReportType.DAILY) {
            return "[SIRENS] " + date + " 전체 리포트";
        }
        String domain = target.domainName() != null ? target.domainName() : target.domainCode(); // 이름이 없으면 코드
        return "[SIRENS] " + date + " " + domain + " 분야 리포트";
    }

    /** HTML 본문: 리포트 제목 + 요약 + "받은 소식에서 보기" 버튼 */
    public String body(ReportMailTarget target, boolean pdfAttached) {
        String link = inboxLink(target.notificationId()); // 예: http://localhost:5173/#inbox/123
        String summary = target.summary() == null
                ? ""
                : "<p style=\"line-height:1.6;color:#333\">"
                        + HtmlUtils.htmlEscape(target.summary()).replace("\n", "<br>") // 줄바꿈 유지
                        + "</p>";
        String pdfNote = pdfAttached
                ? "PDF 리포트를 첨부했어요."
                : "PDF는 받은 소식 화면에서 확인할 수 있어요.";

        // 주의: 아래 HTML 에 % 기호를 쓰면 formatted() 가 오류를 냄 (width:100% 같은 값은 피할 것)
        return """
                <div style="font-family:sans-serif;max-width:600px">
                  <h2 style="color:#111">%s</h2>
                  %s
                  <p><a href="%s" style="display:inline-block;padding:10px 16px;background:#111;color:#fff;text-decoration:none;border-radius:6px">받은 소식에서 보기</a></p>
                  <p style="color:#888;font-size:12px">%s</p>
                </div>
                """.formatted(HtmlUtils.htmlEscape(target.title()), summary, HtmlUtils.htmlEscape(link), pdfNote);
    }

    /**
     * 받은 소식에서 이 메일 한 건을 여는 주소: {프론트 주소}/#inbox/{notificationId}
     * 프론트가 이 번호로 MAIL-02 를 불러 그 메일을 연다 (로그인 전이면 로그인 직후 연다)
     */
    String inboxLink(Long notificationId) {
        String base = properties.reportLinkBaseUrl().replaceAll("/+$", ""); // 끝의 / 제거 → //#inbox 방지
        return base + "/#inbox/" + notificationId;
    }

    /** 첨부 파일 이름 (메일 프로그램에서 깨지지 않게 영문). 예: SIRENS_report_2026-11-26_M5.pdf */
    public String pdfFileName(ReportMailTarget target) {
        String suffix = target.reportType() == ReportType.DAILY ? "ALL" : target.domainCode();
        return "SIRENS_report_" + target.reportDate() + "_" + suffix + ".pdf";
    }
}