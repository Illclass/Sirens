package com.safesiren.backend.global.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 모든 요청에서 "Authorization: Bearer {토큰}" 헤더를 검사하는 필터.
 * 토큰이 유효하고 계정도 지금 쓸 수 있으면 로그인한 사용자로 인식시키고(SecurityContext 에 등록),
 * 아니면 아무것도 하지 않고 넘긴다. (계정 확인은 AccessTokenChecker: 다른 기기 로그인·로그아웃·탈퇴·정지·권한 변경 즉시 반영)
 * (인증이 필요한 API 인데 인증 정보가 없으면 SecurityConfig 의 entryPoint 가 401 처리)
 */
@Component
@RequiredArgsConstructor
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private final JwtProvider jwtProvider;
    private final AccessTokenChecker accessTokenChecker;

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
            }
        }
        chain.doFilter(request, response);
    }
}
