package com.safesiren.backend.notification.batch;

import com.safesiren.backend.report.entity.ReportType;
import java.time.LocalDate;

/**
 * 리포트 메일 1통을 보내는 데 필요한 정보 (NotificationRepository.findReportMailTargets)
 * 생성자 인자 순서 = 쿼리 select 순서
 */
public record ReportMailTarget(
        Long notificationId, // 결과를 기록할 notification 번호, 메일 버튼 링크(#inbox/{번호})
        String email, // 받는 사람 이메일
        Long reportId,
        ReportType reportType, // DAILY / CUSTOM → 메일 제목
        LocalDate reportDate, // 메일 제목 날짜, PDF 파일 이름
        String domainCode, // CUSTOM 분야 코드 (PDF 파일 이름). DAILY 면 null
        String domainName, // CUSTOM 분야 이름 (메일 제목). DAILY 면 null
        String title, // 리포트 제목 (메일 본문)
        String summary, // 리포트 요약 (메일 본문, 없을 수 있음)
        String pdfKey, // PDF S3 키 (없으면 PDF 없이 발송)
        Integer attemptCount // 이 배치가 잡았을 때의 시도 횟수 (보내기 직전 "아직 이 배치 것인지" 확인용)
) {
}