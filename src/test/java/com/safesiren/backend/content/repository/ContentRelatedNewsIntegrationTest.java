package com.safesiren.backend.content.repository;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.groups.Tuple.tuple;

import com.safesiren.backend.content.dto.RelatedContentResponse;
import com.safesiren.backend.content.service.ContentRelatedService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;

@DataJpaTest
@ActiveProfiles("test")
@Import(ContentRelatedService.class)
class ContentRelatedNewsIntegrationTest {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private ContentRelatedService related;

    @BeforeEach
    void insertContents() {
        jdbc.update("""
                INSERT INTO content (content_id, content_type, title, content_date) VALUES
                (501, 'SIREN', '사이렌', CURRENT_TIMESTAMP),
                (502, 'NEWS', '대표 사고 기사', CURRENT_TIMESTAMP),
                (503, 'NEWS', '독립 사고 기사', CURRENT_TIMESTAMP),
                (504, 'NEWS', '연결 없는 기사', CURRENT_TIMESTAMP),
                (505, 'NEWS', '판결 보도', CURRENT_TIMESTAMP),
                (506, 'NEWS', '다른 관련 뉴스', CURRENT_TIMESTAMP),
                (507, 'NEWS', '대표 사고 기사의 직접 연결 판결 보도', CURRENT_TIMESTAMP)
                """);
        jdbc.update("""
                INSERT INTO content_relation (source_content_id, related_content_id, relation_type) VALUES
                (501, 502, 'REPRESENTATIVE_NEWS'),
                (501, 505, 'VERDICT_NEWS'),
                (501, 506, 'RELATED_NEWS'),
                (502, 507, 'VERDICT_NEWS'),
                (503, 505, 'VERDICT_NEWS')
                """);
    }

    @Test
    void 대표_기사는_직접_연결과_사이렌의_판결만_보여준다() {
        assertThat(related.getRelatedContents(502L))
                .extracting(RelatedContentResponse::title, RelatedContentResponse::relationType)
                .containsExactly(
                        tuple("대표 사고 기사의 직접 연결 판결 보도", "VERDICT_NEWS"),
                        tuple("판결 보도", "VERDICT_NEWS"));
    }

    @Test
    void 독립_기사의_직접_연결은_유지하고_연결_없는_기사는_빈_목록을_돌려준다() {
        assertThat(related.getRelatedContents(503L))
                .extracting(RelatedContentResponse::title)
                .containsExactly("판결 보도");
        assertThat(related.getRelatedContents(504L)).isEmpty();
    }

    @Test
    void 같은_판결이_두_경로에_있으면_한_번만_반환하고_사이렌_응답은_유지한다() {
        jdbc.update("""
                INSERT INTO content_relation (source_content_id, related_content_id, relation_type)
                VALUES (502, 505, 'VERDICT_NEWS')
                """);

        assertThat(related.getRelatedContents(502L))
                .extracting(RelatedContentResponse::title)
                .containsExactly("대표 사고 기사의 직접 연결 판결 보도", "판결 보도");
        assertThat(related.getRelatedContents(501L))
                .extracting(RelatedContentResponse::title)
                .containsExactly("다른 관련 뉴스", "판결 보도", "대표 사고 기사");
    }
}
