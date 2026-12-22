package com.safesiren.backend.workdomain.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;

import com.safesiren.backend.workdomain.dto.WorkDomainResponse;
import com.safesiren.backend.workdomain.entity.WorkDomain;
import com.safesiren.backend.workdomain.repository.WorkDomainRepository;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Sort;

/** COMMON-01 서비스 테스트 (DB 없이 가짜 리포지토리로) */
@ExtendWith(MockitoExtension.class)
class WorkDomainServiceTest {

    @Mock
    private WorkDomainRepository workDomainRepository;

    @InjectMocks
    private WorkDomainService workDomainService;

    @Test
    void 코드_순으로_조회해서_응답_모양으로_바꿈() {
        given(workDomainRepository.findAll(Sort.by("code"))).willReturn(List.of(
                WorkDomain.builder().code("M1").name("경영·KPI").tasksDescription("업무1").build(),
                WorkDomain.builder().code("M2").name("정책·감독").tasksDescription("업무2").build()));

        List<WorkDomainResponse> res = workDomainService.getDomains();

        assertThat(res).extracting(WorkDomainResponse::code).containsExactly("M1", "M2");
        assertThat(res.get(0).name()).isEqualTo("경영·KPI");
        assertThat(res.get(0).tasksDescription()).isEqualTo("업무1");
    }
}