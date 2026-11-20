package com.safesiren.backend.global.mail;

import jakarta.mail.MessagingException;
import jakarta.mail.internet.AddressException;
import jakarta.mail.internet.MimeMessage;
import java.time.OffsetDateTime;
import java.util.Hashtable;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;
import javax.naming.NamingException;
import javax.naming.directory.Attribute;
import javax.naming.directory.Attributes;
import javax.naming.directory.DirContext;
import javax.naming.directory.InitialDirContext;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.mail.MailAuthenticationException;
import org.springframework.mail.MailException;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class EmailService {

    private static final Pattern EMAIL_PATTERN =
            Pattern.compile("^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$");

    /** 도메인 업자가 파킹용 MX를 걸어두어 DNS 조회만으로는 통과될 수 있는 대표 오타 도메인 목록 */
    private static final Set<String> TYPO_DOMAINS = Set.of(
            "gamil.com", "gmial.com", "gnail.com", "gmal.com", "gmail.co", "gmail.kr",
            "navr.com", "naevr.com", "naver.co", "naver.net",
            "daun.net", "hanmial.net", "kako.com"
    );

    private final JavaMailSender mailSender;

    @Value("${spring.mail.username:}")
    private String fromAddress;

    /**
     * 이메일 발송 결과 DTO (notification 테이블 컬럼과 1:1 대응)
     * - success: 발송 성공 여부 (true -> SENT, false -> RETRY 또는 FAILED)
     * - messageId: provider_message_id 저장용
     * - sentAt: emailed_at 저장용
     * - errorMessage: email_last_error 저장용 (성공 시 null)
     * - retryable: 일시적 오류라 재시도(RETRY) 대상인지 여부 (주소 오류·인증 실패는 false -> FAILED)
     */
    public record EmailSendResult(
            boolean success,
            String messageId,
            OffsetDateTime sentAt,
            String errorMessage,
            boolean retryable) {

        public static EmailSendResult ok(String messageId) {
            return new EmailSendResult(true, messageId, OffsetDateTime.now(), null, false);
        }

        public static EmailSendResult fail(String errorMessage, boolean retryable) {
            return new EmailSendResult(false, null, null, errorMessage, retryable);
        }
    }

    /** 일반 HTML 이메일 발송 */
    public EmailSendResult sendHtml(String to, String subject, String htmlBody) {
        return sendHtmlWithAttachment(to, subject, htmlBody, null, null);
    }

    /** 첨부파일(PDF, 이미지 등) 포함 HTML 이메일 발송 */
    public EmailSendResult sendHtmlWithAttachment(
            String to, String subject, String htmlBody, String attachmentName, byte[] attachmentBytes) {
        String validationError = validateRecipientAddress(to);
        if (validationError != null) {
            log.warn("Invalid recipient email to={}: {}", to, validationError);
            return EmailSendResult.fail(validationError, false);
        }

        String trimmedTo = to.trim();
        try {
            MimeMessage message = mailSender.createMimeMessage();
            boolean hasAttachment = attachmentName != null && attachmentBytes != null;
            MimeMessageHelper helper = new MimeMessageHelper(message, hasAttachment, "UTF-8");

            if (fromAddress != null && !fromAddress.isBlank()) {
                helper.setFrom(fromAddress);
            }
            helper.setTo(trimmedTo);
            helper.setSubject(subject);
            helper.setText(htmlBody, true);

            if (hasAttachment) {
                helper.addAttachment(attachmentName, new ByteArrayResource(attachmentBytes));
            }

            mailSender.send(message);
            String messageId = message.getMessageID();
            log.info("Email sent to={}, messageId={}", trimmedTo, messageId);
            return EmailSendResult.ok(messageId);

        } catch (AddressException e) {
            log.warn("Invalid email address to={}: {}", trimmedTo, e.getMessage());
            return EmailSendResult.fail("수신 이메일 주소 형식이 올바르지 않습니다: " + e.getMessage(), false);
        } catch (MailAuthenticationException e) {
            log.error("SMTP authentication failed", e);
            return EmailSendResult.fail("메일 서버 인증에 실패했습니다.", false);
        } catch (MailException | MessagingException e) {
            log.error("Failed to send email to={}", trimmedTo, e);
            return EmailSendResult.fail("메일 발송 실패: " + e.getMessage(), true);
        }
    }

    /**
     * 발송 전 수신자 이메일 주소 검증 (형식 + 오타 도메인 + DNS MX 레코드 존재 여부)
     *
     * @return 정상일 경우 null, 오류일 경우 실패 사유 메시지
     */
    private String validateRecipientAddress(String to) {
        if (to == null || to.isBlank()) {
            return "수신 계정의 주소를 확인할 수 없어 전달되지 않았습니다.";
        }
        String trimmed = to.trim();
        if (!EMAIL_PATTERN.matcher(trimmed).matches()) {
            return "수신 이메일 주소 형식이 올바르지 않습니다: " + trimmed;
        }

        String domain = trimmed.substring(trimmed.indexOf('@') + 1).toLowerCase(Locale.ROOT);
        if (TYPO_DOMAINS.contains(domain)) {
            return "잘못된 이메일 도메인(오타 의심)입니다: @" + domain;
        }
        if (!hasMxRecord(domain)) {
            return "메일을 수신할 수 없는 도메인(MX 레코드 없음)입니다: @" + domain;
        }
        return null;
    }

    /** DNS MX 레코드 조회로 해당 도메인에 메일 수신 서버가 존재하는지 확인 */
    private boolean hasMxRecord(String domain) {
        try {
            Hashtable<String, String> env = new Hashtable<>();
            env.put("java.naming.factory.initial", "com.sun.jndi.dns.DnsContextFactory");
            env.put("com.sun.jndi.dns.timeout.initial", "2000");
            env.put("com.sun.jndi.dns.timeout.retries", "1");
            DirContext ictx = new InitialDirContext(env);
            Attributes attrs = ictx.getAttributes(domain, new String[] {"MX"});
            Attribute attr = attrs.get("MX");
            return attr != null && attr.size() > 0;
        } catch (NamingException e) {
            return false;
        }
    }
}