package com.safesiren.backend.user.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.team.entity.Team;
import com.safesiren.backend.user.dto.MyInfoResponse;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserRole;
import com.safesiren.backend.user.entity.UserStatus;
import com.safesiren.backend.user.repository.UserRepository;
import com.safesiren.backend.workdomain.entity.WorkDomain;
import java.time.OffsetDateTime;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** AUTH-04 서비스 단위 테스트: 응답 값, 팀·분야 없음, 탈퇴 401, 정지 403 */
@ExtendWith(MockitoExtension.class)
class UserServiceTest {

    private static final Long USER_ID = 7L;

    @Mock private UserRepository userRepository;
    @Mock private S3UrlService s3UrlService;

    @InjectMocks private UserService userService;

    @Test
    void 팀_분야_사진이_있으면_모두_채워서_줌() {
        User user = activeUser();
        Team team = mock(Team.class);
        given(team.getId()).willReturn(1L);
        given(team.getName()).willReturn("안전보건기획팀");
        WorkDomain domain = mock(WorkDomain.class);
        given(domain.getCode()).willReturn("M5");
        given(domain.getName()).willReturn("위험성평가·재해 대응");
        given(user.getTeam()).willReturn(team);
        given(user.getWorkDomain()).willReturn(domain);
        given(user.getImageKey()).willReturn("profiles/7.png");
        given(s3UrlService.presignGet("profiles/7.png")).willReturn("https://s3/profiles/7.png?sig");

        MyInfoResponse res = userService.getMyInfo(USER_ID);

        assertThat(res.userId()).isEqualTo(USER_ID);
        assertThat(res.email()).isEqualTo("adminm5@test.com");
        assertThat(res.role()).isEqualTo("ADMIN");
        assertThat(res.profileImageUrl()).isEqualTo("https://s3/profiles/7.png?sig");
        assertThat(res.team()).isEqualTo(new MyInfoResponse.TeamInfo(1L, "안전보건기획팀"));
        assertThat(res.domain()).isEqualTo(new MyInfoResponse.DomainInfo("M5", "위험성평가·재해 대응"));
    }

    @Test
    void 팀_분야가_없으면_null() {
        activeUser(); // getTeam·getWorkDomain 은 mock 기본값 null

        MyInfoResponse res = userService.getMyInfo(USER_ID);

        assertThat(res.team()).isNull();
        assertThat(res.domain()).isNull();
        assertThat(res.profileImageUrl()).isNull();
    }

    @Test
    void 탈퇴한_계정이면_401() {
        User user = mock(User.class);
        given(user.getDeletedAt()).willReturn(OffsetDateTime.parse("2026-12-01T00:00:00+09:00"));
        given(userRepository.findWithTeamAndDomainById(USER_ID)).willReturn(Optional.of(user));

        assertThatThrownBy(() -> userService.getMyInfo(USER_ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.AUTH_UNAUTHORIZED);
    }

    @Test
    void 정지된_계정이면_403() {
        User user = mock(User.class);
        given(user.getStatus()).willReturn(UserStatus.SUSPENDED);
        given(userRepository.findWithTeamAndDomainById(USER_ID)).willReturn(Optional.of(user));

        assertThatThrownBy(() -> userService.getMyInfo(USER_ID))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.USER_SUSPENDED);
    }

    /** 활성 계정 (기본값: 팀·분야·사진 없음) */
    private User activeUser() {
        User user = mock(User.class);
        given(user.getId()).willReturn(USER_ID);
        given(user.getName()).willReturn("정하준");
        given(user.getEmail()).willReturn("adminm5@test.com");
        given(user.getRole()).willReturn(UserRole.ADMIN);
        given(user.getStatus()).willReturn(UserStatus.ACTIVE);
        given(userRepository.findWithTeamAndDomainById(USER_ID)).willReturn(Optional.of(user));
        return user;
    }
}
