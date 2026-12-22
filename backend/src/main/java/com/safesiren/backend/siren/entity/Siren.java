package com.safesiren.backend.siren.entity;

import com.safesiren.backend.content.entity.Content;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToOne;
import jakarta.persistence.Table;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * 중대재해 사이렌 포스터에서 뽑은 사고 정보 (소식 1건당 1행). 수집 쪽이 채우고 백엔드는 조회만 한다.
 * title(포스터 원본 제목), published_time, embedding(AI 검색용 벡터)은 현재 API 에서 쓰지 않아 매핑하지
 * 않음.
 * 응답 제목은 content.title 을 쓴다.
 */
@Entity // JPA 엔티티 표시
@Table(name = "sirens") // sirens 테이블과 연결
@Getter // getter 자동 생성
@NoArgsConstructor(access = AccessLevel.PROTECTED) // JPA 용 빈 생성자 (밖에서 new 금지)
public class Siren {

    @Id // PK
    @Column(name = "id")
    private UUID id; // DB 타입이 UUID → 자바 UUID (DB 가 gen_random_uuid() 로 자동 생성)

    @OneToOne(fetch = FetchType.LAZY) // 1:1 관계 (소식 1건 ↔ 사이렌 1행, content_id 가 UNIQUE)
                                      // LAZY: content 를 실제로 꺼내 쓸 때만 DB 조회 (기본값 EAGER 는 항상 같이 조회해서 낭비)
    @JoinColumn(name = "content_id", nullable = false) // 연결에 쓰는 FK 컬럼 이름
    private Content content; // 이 사이렌이 속한 소식 (제목·분석 문구는 여기서 가져옴)

    @ManyToOne(fetch = FetchType.LAZY) // N:1 관계 (사이렌 여러 건 → 재해유형 하나)
    @JoinColumn(name = "accident_type_id") // FK 컬럼 (NULL 허용이라 nullable 생략)
    private AccidentType accidentType; // 없을 수 있음

    @Column(name = "region", length = 100)
    private String region; // 발생 지역 (예: '충북 영동군')

    @Column(name = "industry", columnDefinition = "TEXT") // columnDefinition: DB 컬럼 타입을 TEXT 로 직접 지정
    private String industry; // (지정 안 하면 VARCHAR 로 보고 ddl validate 에서 타입 불일치 가능)

    @Column(name = "cause_object", length = 200)
    private String causeObject; // 기인물 (예: '시멘트 배합기')

    @Column(name = "accident_date")
    private LocalDate accidentDate; // DATE → LocalDate (날짜만)

    @Column(name = "accident_time")
    private LocalTime accidentTime; // TIME → LocalTime (시각만)

    @Column(name = "published_date")
    private LocalDate publishedDate; // 상세 머리 부분에 보이는 날짜

    @Column(name = "description", columnDefinition = "TEXT")
    private String description; // 사고 개요 문장

    @JdbcTypeCode(SqlTypes.JSON) // Hibernate 6 기능: DB 의 JSON 값 ↔ 자바 객체 자동 변환
                                 // ["대책1", "대책2"] ↔ List.of("대책1", "대책2")
    @Column(name = "prevention_measures", columnDefinition = "jsonb")
    private List<String> preventionMeasures; // 예방 대책 목록 (⚠️ 문자열 배열이 아니면 변환 실패 → 수집팀 확인 필요)

    @Column(name = "source_image_url", columnDefinition = "TEXT")
    private String sourceImageUrl; // 외부 원본 포스터 주소 (안전보건공단 등)

    @Column(name = "image_key", columnDefinition = "TEXT")
    private String imageKey; // 우리 S3 에 저장한 포스터 파일 키 (예: 'sirens/3.jpg')
}
