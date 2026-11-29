package com.safesiren.backend.source.dto;

/**
 * CONTENT-04 훈령·예규·고시 원문 정보 (네이티브 쿼리 결과용, getter 이름 = 쿼리 별칭)
 * 담당부서·본문·원문 주소는 ContentSourceRow 에 이미 있어서 여기엔 엔티티에 없는 두 칸(구분·발령번호)과 원문 번호만
 */
public interface InstructionSourceMeta {

    String getSourceCategory(); // 구분: '고시' / '훈령' / '예규' (source_document.source_category)

    String getRuleNumber(); // 발령번호 (metadata 의 rule_number), 없으면 null

    Long getDocumentId(); // 원문 번호 (PK, 항상 값이 있음 → 결과가 "전부 null"이 되지 않게)
}
