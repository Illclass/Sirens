package com.safesiren.backend.workdomain.service;

import com.safesiren.backend.workdomain.dto.WorkDomainResponse;
import com.safesiren.backend.workdomain.repository.WorkDomainRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 담당 분야 (COMMON-01) */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true) // 조회 전용
public class WorkDomainService {

    private final WorkDomainRepository workDomainRepository;

    /** COMMON-01: 담당 분야 전체를 코드 순(M1 → M7)으로. 7개뿐이라 페이지 없음 */
    public List<WorkDomainResponse> getDomains() {
        return workDomainRepository.findAll(Sort.by("code")).stream()
                .map(WorkDomainResponse::from)
                .toList();
    }
}