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

/** 정보 리포트 (REPORT-01 달력) */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class ReportService {

    private final ReportRepository reportRepository;
    private final UserRepository userRepository;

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

    /** 로그인한 사람의 담당 분야 코드 (없으면 null) */
    private String findMyDomain(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_UNAUTHORIZED)); // 토큰은 있는데 사용자가 없음
        WorkDomain workDomain = user.getWorkDomain(); // 담당 분야가 없을 수 있음 (users.domain_code NULL 허용)
        return workDomain == null ? null : workDomain.getCode();
    }
}