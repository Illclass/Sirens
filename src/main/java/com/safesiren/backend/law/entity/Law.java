package com.safesiren.backend.law.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 법령·행정규칙 마스터 (예: 산업안전보건법). 수집 쪽이 채우고 백엔드는 조회만 한다. */
@Entity
@Table(name = "laws")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Law {

    @Id
    @Column(name = "law_id", length = 100)
    private String id; // 법령 ID (예: '001766'). 숫자처럼 보이지만 앞자리 0이 있어서 문자열

    @Column(name = "law_name", nullable = false, columnDefinition = "TEXT")
    private String name; // 법령 이름 (예: '산업안전보건법')

    @Column(name = "law_type", length = 100)
    private String lawType; // 법령 종류 (예: '법률', '대통령령', '고용노동부령')
}
