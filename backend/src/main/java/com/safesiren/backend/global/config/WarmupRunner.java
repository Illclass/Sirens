package com.safesiren.backend.global.config;

import com.safesiren.backend.global.security.JwtProvider;
import com.safesiren.backend.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;

@Slf4j
@Component
@RequiredArgsConstructor
public class WarmupRunner implements ApplicationRunner {

    private final StringRedisTemplate redis;
    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtProvider jwtProvider;

    @Override
    public void run(ApplicationArguments args) {
        long start = System.currentTimeMillis();
        try {
            // 1. Redis(Lettuce) 첫 연결 수립
            redis.hasKey("__warmup__");

            // 2. DB 커넥션 & Hibernate(@EntityGraph) 쿼리 플랜 워밍업
            userRepository.findByEmailAndDeletedAtIsNull("__warmup__");

            // 3. BCrypt 클래스 로딩 & JIT 워밍업
            String hash = passwordEncoder.encode("warmup");
            passwordEncoder.matches("warmup", hash);

            // 4. JWT 서명/파싱 워밍업
            String token = jwtProvider.createAccessToken(0L, "USER", "warmup");
            jwtProvider.parse(token);

            log.info("Warmup completed in {}ms", System.currentTimeMillis() - start);
        } catch (Exception e) {
            log.warn("Warmup failed (ignored): {}", e.getMessage());
        }
    }
}