package com.safesiren.backend.report.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.report.dto.ReportCalendarResponse;
import com.safesiren.backend.report.dto.ReportDay;
import com.safesiren.backend.report.repository.ReportRepository;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.repository.UserRepository;
import com.safesiren.backend.workdomain.entity.WorkDomain;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.report.dto.ReportBlock;
import com.safesiren.backend.report.dto.ReportDetailResponse;
import com.safesiren.backend.report.dto.ReportItem;
import com.safesiren.backend.report.entity.Report;
import com.safesiren.backend.report.repository.ReportContentRepository;
import com.safesiren.backend.siren.entity.Siren;
import com.safesiren.backend.siren.repository.SirenRepository;
import com.safesiren.backend.workdomain.repository.WorkDomainRepository;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/** 정보 리포트 (REPORT-01 달력, REPORT-02 상세) */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class ReportService {

    private final ReportRepository reportRepository;
    private final UserRepository userRepository;
    private final ReportContentRepository reportContentRepository;
    private final SirenRepository sirenRepository;
    private final WorkDomainRepository workDomainRepository;
    private final S3UrlService s3UrlService;
    private final ReportBodyParser reportBodyParser;

    /** PDF 링크 유효 시간(초) — S3UrlService 의 presigned URL 유효 시간(10분)과 같게 */
    private static final int PDF_EXPIRES_IN_SECONDS = 600;

    /** 본문 블록 종류 (파서가 대문자로 맞춰 줌) */
    private static final String KIND_LEAD = "LEAD";
    private static final String KIND_SECTION = "SECTION";
    private static final String KIND_OTHER = "OTHER";

    /**
     * REPORT-01 정보 리포트 달력
     * - 로그인한 사람의 담당 분야 리포트(CUSTOM)만 보여 줌 (전체 리포트 DAILY 는 메일 전용)
     * - 담당 분야가 없으면 빈 달력 (domainCode = null, days = [])
     */
    public ReportCalendarResponse getCalendar(Long userId, YearMonth month) {
        // 1. 내 담당 분야
        String domain = findMyDomain(userId);
        if (domain == null) {
            return new ReportCalendarResponse(month.toString(), null, List.of()); // 프론트: "담당 분야 미설정" 안내
        }

        // 2. 조회 기간: 그 달 1일 ~ 말일 (말일은 30·31·28·29 자동 계산)
        LocalDate start = month.atDay(1);
        LocalDate end = month.atEndOfMonth();

        // 3. 내 분야의 리포트 날짜들
        List<ReportDay> days = reportRepository.findCustomDays(domain, start, end);
        return new ReportCalendarResponse(month.toString(), domain, days);
    }

    /**
     * REPORT-02 정보 리포트 상세
     * - 로그인만 하면 조회 가능 (다른 분야 리포트도 열림, 명세 기준)
     * - 본문이 없거나 형식이 달라도 500 없이 빈 값으로 (PDF 만 있는 리포트도 정상 응답)
     */
    public ReportDetailResponse getReport(Long reportId) {
        // 1. 리포트 (없으면 404)
        Report report = reportRepository.findById(reportId)
                .orElseThrow(() -> new BusinessException(ErrorCode.COMMON_NOT_FOUND));

        // 2. 본문 블록 읽기 → 종류별로 나누기 (모르는 kind 는 어디에도 안 들어감)
        List<ReportBlock> blocks = reportBodyParser.parse(report.getId(), report.getBodyParagraphs());
        String lead = blocks.stream()
                .filter(b -> KIND_LEAD.equals(b.kind()))
                .map(ReportBlock::text)
                .filter(Objects::nonNull)
                .findFirst() // LEAD 는 1개 (여러 개여도 첫 번째만)
                .orElse(null);
        List<ReportBlock> sectionBlocks = filterByKind(blocks, KIND_SECTION);
        List<ReportBlock> otherBlocks = filterByKind(blocks, KIND_OTHER);

        // 3. 사진용 사이렌을 한 번에 조회 → Map(소식 번호 → 사이렌)
        Map<Long, Siren> sirenByContentId = findSirens(sectionBlocks, otherBlocks);

        // 4. 블록 → 응답 Section (사진 붙이기)
        List<ReportDetailResponse.Section> sections = sectionBlocks.stream()
                .map(b -> toSection(b, sirenByContentId))
                .toList();
        List<ReportDetailResponse.Section> otherSections = otherBlocks.stream()
                .map(b -> toSection(b, sirenByContentId))
                .toList();

        // 5. 함께 볼 최근 소식 (sort_order 순)
        List<ReportItem> items = reportContentRepository.findItems(reportId);

        // 6. PDF: 키가 있으면 10분짜리 링크, 없으면 링크·유효 시간 둘 다 null
        String pdfUrl = s3UrlService.presignGet(report.getPdfKey()); // 키가 null 이면 null 반환
        Integer pdfExpiresIn = pdfUrl == null ? null : PDF_EXPIRES_IN_SECONDS;

        return new ReportDetailResponse(
                report.getId(),
                report.getReportType(),
                report.getReportDate(),
                toDomain(report), // 7. 분야 (CUSTOM 만)
                report.getTitle(),
                report.getSummary(),
                report.getHeadline(),
                lead,
                sections,
                otherSections,
                items,
                pdfUrl,
                pdfExpiresIn);
    }

    /** 원하는 종류의 블록만 순서대로 */
    private List<ReportBlock> filterByKind(List<ReportBlock> blocks, String kind) {
        return blocks.stream()
                .filter(b -> kind.equals(b.kind()))
                .toList();
    }

    /** 블록들의 imageContentId 를 모아 사이렌을 한 번에 조회 (사진이 없으면 쿼리 안 함) */
    private Map<Long, Siren> findSirens(List<ReportBlock> sectionBlocks, List<ReportBlock> otherBlocks) {
        Set<Long> contentIds = Stream.concat(sectionBlocks.stream(), otherBlocks.stream())
                .map(ReportBlock::imageContentId)
                .filter(Objects::nonNull)
                .collect(Collectors.toSet());
        if (contentIds.isEmpty()) {
            return Map.of(); // 빈 IN () 쿼리 방지
        }
        return sirenRepository.findAllByContentIds(contentIds).stream()
                .collect(Collectors.toMap(s -> s.getContent().getId(), Function.identity()));
    }

    /** 블록 하나 → 응답 Section. 사진: S3 키 → 외부 원본 주소 → 둘 다 없으면 null */
    private ReportDetailResponse.Section toSection(ReportBlock block, Map<Long, Siren> sirenByContentId) {
        ReportDetailResponse.Image image = null;
        Siren siren = block.imageContentId() == null ? null : sirenByContentId.get(block.imageContentId());
        if (siren != null) {
            String url = s3UrlService.presignGet(siren.getImageKey()); // 키가 없으면 null
            if (url == null) {
                url = siren.getSourceImageUrl(); // 외부 원본 주소 (이것도 없을 수 있음)
            }
            if (url != null) {
                image = new ReportDetailResponse.Image(block.imageContentId(), url, block.caption());
            }
        }
        return new ReportDetailResponse.Section(block.title(), block.body(), image);
    }

    /** CUSTOM 리포트의 분야 { code, name }. DAILY 는 null */
    private ReportDetailResponse.Domain toDomain(Report report) {
        String code = report.getDomainCode();
        if (code == null) {
            return null; // DAILY
        }
        String name = workDomainRepository.findById(code)
                .map(d -> d.getName())
                .orElse(null); // FK 가 있어 거의 없지만, 못 찾아도 화면이 깨지지 않게
        return new ReportDetailResponse.Domain(code, name);
    }

    /** 로그인한 사람의 담당 분야 코드 (없으면 null) */
    private String findMyDomain(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_UNAUTHORIZED)); // 토큰은 있는데 사용자가 없음
        WorkDomain workDomain = user.getWorkDomain(); // 담당 분야가 없을 수 있음 (users.domain_code NULL 허용)
        return workDomain == null ? null : workDomain.getCode();
    }
}