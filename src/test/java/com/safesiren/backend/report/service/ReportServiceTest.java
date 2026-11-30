package com.safesiren.backend.report.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.entity.ReportType;
import com.safesiren.backend.report.repository.ReportContentRepository;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.siren.repository.SirenRepository;
import com.safesiren.backend.workdomain.repository.WorkDomainRepository;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** 리포트 본문의 PDF 링크 테스트 (DB·S3 없이 가짜 객체로) */
@ExtendWith(MockitoExtension.class)
class ReportServiceTest {

    private static final String PDF_KEY = "reports/2026-11-26-M5.pdf";

    @Mock
    private ReportRepository reportRepository;

    @Mock
    private ReportContentRepository reportContentRepository;

    @Mock
    private SirenRepository sirenRepository;

    @Mock
    private WorkDomainRepository workDomainRepository;

    @Mock
    private S3UrlService s3UrlService;

    @Mock
    private ReportBodyParser reportBodyParser;

    @InjectMocks
    private ReportService reportService;

    @Test
    void PDF_가_있으면_보기_링크와_다운로드_링크를_같이_줌() {
        givenReport("M5", PDF_KEY);
        given(workDomainRepository.findById("M5")).willReturn(Optional.empty());
        given(s3UrlService.presignPdfView(PDF_KEY)).willReturn("https://s3/view");
        given(s3UrlService.presignDownload(PDF_KEY, "SIRENS_report_2026-11-26_M5.pdf")).willReturn("https://s3/download");

        ReportDetailResponse res = reportService.getReport(101L);

        assertThat(res.pdfUrl()).isEqualTo("https://s3/view");
        assertThat(res.pdfDownloadUrl()).isEqualTo("https://s3/download");
        assertThat(res.pdfExpiresIn()).isEqualTo(600);
    }

    @Test
    void 전체_리포트의_다운로드_파일_이름은_ALL() {
        givenReport(null, PDF_KEY); // DAILY 는 분야 없음
        given(s3UrlService.presignDownload(PDF_KEY, "SIRENS_report_2026-11-26_ALL.pdf")).willReturn("https://s3/download");

        assertThat(reportService.getReport(101L).pdfDownloadUrl()).isEqualTo("https://s3/download");
    }

    @Test
    void PDF_가_없으면_링크와_유효시간_모두_null() {
        givenReport(null, null);

        ReportDetailResponse res = reportService.getReport(101L);

        assertThat(res.pdfUrl()).isNull();
        assertThat(res.pdfDownloadUrl()).isNull();
        assertThat(res.pdfExpiresIn()).isNull();
    }

    /** 본문·함께 볼 소식은 비어 있는 리포트 101번 (domainCode 가 null 이면 DAILY) */
    private void givenReport(String domainCode, String pdfKey) {
        Report report = mock(Report.class);
        given(report.getReportType()).willReturn(domainCode == null ? ReportType.DAILY : ReportType.CUSTOM);
        given(report.getReportDate()).willReturn(LocalDate.of(2026, 11, 26));
        given(report.getDomainCode()).willReturn(domainCode);
        given(report.getPdfKey()).willReturn(pdfKey);
        given(reportRepository.findById(101L)).willReturn(Optional.of(report));
        given(reportBodyParser.parse(any(), any())).willReturn(List.of());
        given(reportContentRepository.findItems(101L)).willReturn(List.of());
    }
}