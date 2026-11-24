package com.safesiren.backend.user.service;

import com.safesiren.backend.global.exception.BusinessException;
import com.safesiren.backend.global.exception.ErrorCode;
import com.safesiren.backend.global.s3.S3UrlService;
import com.safesiren.backend.scrap.repository.ScrapRepository;
import com.safesiren.backend.user.dto.MyInfoResponse;
import com.safesiren.backend.user.entity.User;
import com.safesiren.backend.user.entity.UserStatus;
import com.safesiren.backend.user.repository.UserRepository;
import com.safesiren.backend.widget.repository.UserWidgetRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 내 정보 조회(AUTH-04) */
@Service
@RequiredArgsConstructor // 아래 final 필드 4개를 스프링이 자동으로 넣어줌
@Transactional(readOnly = true) // 이 클래스의 메서드는 조회 전용 트랜잭션 안에서 실행
public class UserService {

    private final UserRepository userRepository;
    private final UserWidgetRepository userWidgetRepository;
    private final ScrapRepository scrapRepository;
    private final S3UrlService s3UrlService;

    public MyInfoResponse getMyInfo(Long userId) {
        // ① 사용자 + 팀 + 분야 조회
        // 없거나(.orElseThrow) 탈퇴했으면(.filter) → 401 (다시 로그인하게)
        User user = userRepository.findWithTeamAndDomainById(userId)
                .filter(u -> u.getDeletedAt() == null)
                .orElseThrow(() -> new BusinessException(ErrorCode.AUTH_UNAUTHORIZED));

        // ② 정지 계정 → 403
        if (user.getStatus() == UserStatus.SUSPENDED) {
            throw new BusinessException(ErrorCode.USER_SUSPENDED);
        }

        var team = user.getTeam(); // 팀이 없을 수 있음 (team_id NULL 허용)
        var domain = user.getWorkDomain(); // 담당 분야가 없을 수 있음

        // ③ 응답 만들기
        return new MyInfoResponse(
                user.getId(),
                user.getName(),
                user.getEmail(),
                user.getRole().name(), // enum → "ADMIN"/"USER" 글자
                s3UrlService.presignGet(user.getImageKey()), // 사진 키 → 10분 주소 (없으면 null)
                team == null ? null : new MyInfoResponse.TeamInfo(team.getId(), team.getName()),
                domain == null ? null : new MyInfoResponse.DomainInfo(domain.getCode(), domain.getName()),
                new MyInfoResponse.Usage(
                        userWidgetRepository.countByUserIdAndEnabledTrue(userId), // 구독 위젯 수
                        scrapRepository.countByUserId(userId))); // 저장한 소식 수
    }
}
