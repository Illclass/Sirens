package com.safesiren.backend.global.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.exception.ErrorResponse;
import com.safesiren.backend.global.security.JwtAuthenticationFilter;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;

/** Spring Security 전체 설정: 어떤 URL 을 누구에게 열어줄지, JWT 필터 연결, CORS */
@Configuration
@EnableWebSecurity
@RequiredArgsConstructor
public class SecurityConfig {

    private final JwtAuthenticationFilter jwtAuthenticationFilter;
    private final ObjectMapper objectMapper; // 에러 응답을 JSON 으로 쓰기 위해 사용

    @Value("${cors.allowed-origins:http://localhost:5173,http://localhost:3000}")
    private List<String> allowedOrigins;

    /** 비밀번호 해시/검증용 (BCrypt) */
    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception {
        http
                .csrf(AbstractHttpConfigurer::disable) // 토큰 방식이라 CSRF 보호 불필요
                .cors(cors -> cors.configurationSource(corsConfigurationSource()))
                .formLogin(AbstractHttpConfigurer::disable) // 기본 로그인 폼 사용 안 함
                .httpBasic(AbstractHttpConfigurer::disable) // Basic 인증 사용 안 함
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS)) // 세션 미사용
                .authorizeHttpRequests(auth -> auth
                        // 문서·헬스체크는 누구나
                        // 문서는 누구나
                        .requestMatchers(
                                "/api/swagger-ui/**",
                                "/api/swagger-ui.html",
                                "/api/v3/api-docs/**")
                        .permitAll()
                        // Actuator 는 쿠버네티스 헬스체크(health)·프로메테우스 수집(prometheus)만 열어 둠
                        .requestMatchers(
                                "/actuator/health",
                                "/actuator/health/**",
                                "/actuator/prometheus")
                        .permitAll()
                        // 그 밖의 Actuator 는 전부 차단 (나중에 env·heapdump 등이 실수로 노출 설정돼도 열리지 않게)
                        .requestMatchers("/actuator/**").denyAll()
                        // 로그인·토큰 재발급·로그아웃은 Access 토큰 없이 호출 가능 (로그아웃은 Refresh 쿠키로 처리)
                        .requestMatchers("/api/auth/login", "/api/auth/refresh", "/api/auth/logout").permitAll()
                        // 기획담당자 전용 API
                        .requestMatchers("/api/admin/**").hasRole("ADMIN")
                        // 나머지는 로그인 필수
                        .anyRequest().authenticated())
                .exceptionHandling(e -> e
                        // 인증 정보가 없거나 잘못됨 → 401 AUTH_UNAUTHORIZED
                        .authenticationEntryPoint((req, res, ex) -> writeError(res, ErrorCode.AUTH_UNAUTHORIZED))
                        // 로그인했지만 권한 부족 → 403 AUTH_FORBIDDEN
                        .accessDeniedHandler((req, res, ex) -> writeError(res, ErrorCode.AUTH_FORBIDDEN)))
                // 우리 JWT 필터를 기본 로그인 필터보다 먼저 실행
                .addFilterBefore(jwtAuthenticationFilter, UsernamePasswordAuthenticationFilter.class);

        return http.build();
    }

    /**
     * Security 단계에서 난 에러는 컨트롤러 밖이라 GlobalExceptionHandler 가 못 잡으므로 직접 JSON 으로 쓴다.
     */
    private void writeError(HttpServletResponse res, ErrorCode code) throws IOException {
        res.setStatus(code.getStatus().value());
        res.setContentType("application/json;charset=UTF-8");
        objectMapper.writeValue(res.getWriter(), ErrorResponse.of(code));
    }

    /** CORS 설정: 환경변수(CORS_ALLOWED_ORIGINS)에 지정된 출처만 허용 */
    @Bean
    public CorsConfigurationSource corsConfigurationSource() {
        List<String> origins = allowedOrigins.stream()
                .map(String::trim)
                .filter(origin -> !origin.isEmpty())
                .toList();

        CorsConfiguration configuration = new CorsConfiguration();
        configuration.setAllowedOrigins(origins);
        configuration.setAllowedMethods(List.of("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"));
        configuration.setAllowedHeaders(List.of("*"));
        configuration.setAllowCredentials(true); // Refresh 쿠키 전송을 위해 필요

        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", configuration);
        return source;
    }
}