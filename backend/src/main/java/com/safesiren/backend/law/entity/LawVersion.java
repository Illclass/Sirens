package com.safesiren.backend.law.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.time.LocalDate;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 법령 개정 버전 (법령 1개 → 버전 여러 개). 수집 쪽이 채우고 백엔드는 조회만 한다.
 * full_text_status(수집 진행 상태)는 백엔드에서 안 써서 매핑하지 않음
 */
@Entity
@Table(name = "law_versions")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LawVersion {

    @Id
    @Column(name = "law_key", length = 150)
    private String lawKey; // 버전 키 (예: '001766:291447:20261027' = 법령ID:공포번호:시행일)

    @ManyToOne(fetch = FetchType.LAZY) // N:1 (버전 여러 개 → 법령 하나)
    @JoinColumn(name = "law_id", nullable = false)
    private Law law;

    @Column(name = "promulgation_date")
    private LocalDate promulgationDate; // 공포일

    @Column(name = "promulgation_number", length = 100)
    private String promulgationNumber; // 공포번호

    @Column(name = "effective_date")
    private LocalDate effectiveDate; // 시행일
}
