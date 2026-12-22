package com.safesiren.backend.global.logging;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * /api/** 요청이 끝날 때마다 "메서드 경로 -> 상태코드 (소요시간)" 한 줄을 남긴다.
 * Spring Security 보다 먼저 실행되므로 401/403 도 함께 기록된다.
 * 요청/응답 본문, 헤더(Authorization), 쿠키, 쿼리스트링은 민감정보가 있을 수 있어 기록하지 않는다.
 */
@Slf4j
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class RequestLoggingFilter extends OncePerRequestFilter {

    /** /api/** 만 기록한다. actuator(헬스체크)와 Swagger 문서는 제외. */
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String uri = request.getRequestURI();
        return !uri.startsWith("/api/")
                || uri.startsWith("/api/swagger-ui")
                || uri.startsWith("/api/v3/api-docs");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
            FilterChain chain) throws ServletException, IOException {
        long start = System.currentTimeMillis();
        try {
            chain.doFilter(request, response);
        } finally {
            long elapsed = System.currentTimeMillis() - start;
            int status = response.getStatus();
            if (status >= 500) {
                log.error("{} {} -> {} ({}ms)", request.getMethod(), request.getRequestURI(), status, elapsed);
            } else {
                log.info("{} {} -> {} ({}ms)", request.getMethod(), request.getRequestURI(), status, elapsed);
            }
        }
    }
}
