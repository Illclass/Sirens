package com.safesiren.backend.siren.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** 재해유형 기준 데이터 (예: 추락, 끼임). 수집·AI 쪽이 채우고 백엔드는 조회만 한다. */
@Entity
@Table(name = "accident_types")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AccidentType {

    @Id
    @Column(name = "id")
    private Short id; // DB 타입이 SMALLINT 라서 Short (Integer 로 하면 ddl validate 에서 타입 불일치)

    @Column(name = "name", nullable = false, length = 100)
    private String name; // 화면·응답에 쓰는 이름 (예: '추락')

    @Column(name = "code", nullable = false, length = 100)
    private String code;
}
