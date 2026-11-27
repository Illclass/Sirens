package com.safesiren.backend.global.config;

import com.safesiren.backend.notification.batch.MailBatchProperties;
import net.javacrumbs.shedlock.core.LockProvider;
import net.javacrumbs.shedlock.provider.redis.spring.RedisLockProvider;
import net.javacrumbs.shedlock.spring.annotation.EnableSchedulerLock;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * 스케줄 작업 설정
 * - @EnableScheduling: @Scheduled 메서드를 정해진 때에 실행
 * - @EnableSchedulerLock: 파드가 여러 개여도 같은 작업은 한 파드만 실행 (락은 Redis)
 */
@Configuration
@EnableScheduling
@EnableSchedulerLock(defaultLockAtMostFor = "PT10M") // 파드가 죽어도 락은 최대 10분 뒤 자동으로 풀림
@EnableConfigurationProperties(MailBatchProperties.class)
public class SchedulingConfig {

    /** 락 저장소: Redis (키 예: job-lock:safesiren:mailSend) */
    @Bean
    public LockProvider lockProvider(RedisConnectionFactory connectionFactory) {
        return new RedisLockProvider(connectionFactory, "safesiren");
    }
}