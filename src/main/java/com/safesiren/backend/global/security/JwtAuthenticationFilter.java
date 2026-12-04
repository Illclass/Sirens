package com.safesiren.backend.global.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.exception.ErrorResponse;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpHeaders;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.TransactionException;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 모든 요청에서 "Authorization: Bearer {토큰}" 헤더를 검사하는 필터.
 * 토큰이 유효하고 계정도 지금 쓸 수 있으면 로그인한 사용자로 인식시키고(SecurityContext 에 등록),
 * 아니면 아무것도 하지 않고 넘긴다. (계정 확인은 AccessTokenChecker: 다른 기기 로그인·로그아웃·탈퇴·정지·권한 변경 즉시 반영)
 * (인증이 필요한 API 인데 인증 정보가 없으면 SecurityConfig 의 entryPoint 가 401 처리)
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    /** 로그인·재발급·로그아웃은 Access 토큰이 필요 없으므로 확인하지 않음 (프론트가 헤더를 붙여 보내도 Redis·DB 조회 안 함) */
    private static final String AUTH_PATH_PREFIX = "/api/auth/";

    private final JwtProvider jwtProvider;
    private final AccessTokenChecker accessTokenChecker;
    private final ObjectMapper objectMapper; // Redis·DB 장애 시 공통 에러 형식(JSON)으로 응답

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        return path.startsWith(AUTH_PATH_PREFIX);
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
            FilterChain chain) throws ServletException, IOException {
        String header = request.getHeader(HttpHeaders.AUTHORIZATION);
        if (header != null && header.startsWith("Bearer ")) {
            try {
                Claims claims = jwtProvider.parse(header.substring(7)); // "Bearer " 이후가 토큰

                // Access 토큰만 인증에 사용한다 (Refresh 토큰으로는 일반 API 호출 불가)
                if (JwtProvider.TYPE_ACCESS.equals(claims.get("type", String.class))) {
                    Long userId = Long.valueOf(claims.getSubject());

                    // 권한은 토큰의 role 이 아니라 DB 의 지금 값 (다른 기기 로그인·로그아웃·탈퇴·정지면 빈 값 → 인증 안 함)
                    String sessionId = claims.get(JwtProvider.CLAIM_SESSION_ID, String.class);
                    accessTokenChecker.currentRole(userId, sessionId).ifPresent(role -> {
                        // principal = userId, 권한 = ROLE_USER / ROLE_ADMIN
                        var auth = new UsernamePasswordAuthenticationToken(
                                userId, null, List.of(new SimpleGrantedAuthority("ROLE_" + role.name())));
                        SecurityContextHolder.getContext().setAuthentication(auth);
                    });
                }

            } catch (JwtException | IllegalArgumentException ignored) {
                // 만료/위조 토큰: 인증 없이 통과시킴 → 보호된 API 는 401 이 된다
            } catch (DataAccessException | TransactionException e) {
                // Redis·DB 장애: 401 로 보내면 프론트가 로그아웃시키므로, 공통 형식의 500 으로 응답하고 끝냄
                // (필터는 컨트롤러 밖이라 GlobalExceptionHandler 가 못 잡음. DB 연결 실패는 TransactionException 계열이라 함께 잡음.
                //  놓치면 /error 로 넘어가 인증 없는 요청으로 처리돼 401 이 나감)
                log.error("[AUTH] 계정 확인 중 Redis·DB 오류", e);
                response.setStatus(ErrorCode.INTERNAL_SERVER_ERROR.getStatus().value());
                response.setContentType("application/json;charset=UTF-8");
                objectMapper.writeValue(response.getWriter(), ErrorResponse.of(ErrorCode.INTERNAL_SERVER_ERROR));
                return;
            }
        }
        chain.doFilter(request, response);
    }
}
