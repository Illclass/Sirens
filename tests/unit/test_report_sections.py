import unittest
from unittest.mock import patch

from app.reports.daily.drafting import generate_daily_reports
from app.reports.render import check_siren_url_template, render_daily_report, render_index
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client


def sections(markup):
    """섹션별 HTML을 나눕니다. 분야마다 섹션 순서가 다르고 빈 섹션은 없으므로 화면에 나온 순서대로 자릅니다."""

    found = sorted((markup.index(f'id="{code}-title"'), code) for code in ("incident", "law", "verdict", "policy")
                   if f'id="{code}-title"' in markup)
    ends = [position for position, _ in found[1:]] + [len(markup)]
    return {code: markup[position:end] for (position, code), end in zip(found, ends)}


def siren(base, key, accident_date, accident_time, title):
    return key, {**base, "title": title, "accident_date": accident_date, "accident_time": accident_time}


class SectionLayoutTests(unittest.TestCase):
    def test_empty_day_leaves_out_every_section_in_a_domain_report(self):
        bundle = generate_daily_reports(evidence_payload(section=None))
        markup = render_daily_report(bundle, "M6")

        self.assertEqual(sections(markup), {})
        self.assertIn("새로 배정된 소식이 없습니다", markup)

    def test_items_are_split_by_source_and_deadlines_stay_in_the_header(self):
        bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
        markup = render_daily_report(bundle, "M6")
        header = markup.split('id="priority-title"', 1)[0]
        parts = sections(markup)

        self.assertIn(ENTRY["title"], parts["incident"])
        self.assertNotIn("· 주 담당", parts["incident"])
        self.assertIn("주요 마감일 · 의견 제출", header)
        self.assertIn('id="deadline-1"', header)
        self.assertEqual(list(parts), ["incident"])  # 소식이 없는 법령·판결·보도자료 섹션은 싣지 않습니다.
        self.assertNotIn("report-badge", markup)

    def test_domains_order_sections_by_role(self):
        from app.reports.render import section_order

        # 담당자 리포트는 법령·정책 변화 중심이라 모든 분야가 법령 → 정책 → 판결 순서입니다.
        for domain in ("M1", "M2", "M5", "M7"):
            self.assertEqual(section_order(domain), ["law", "policy", "verdict", "incident"])
        self.assertEqual(section_order(), ["incident", "law", "verdict", "policy"])

    def test_sirens_are_ordered_by_accident_date_and_time(self):
        bundle = generate_daily_reports(evidence_payload(), client=model_client(ENTRY))
        entry = bundle["reports"]["M6"]["primary"][0]
        base = bundle["evidence"][INCIDENT]
        records = dict((
            siren(base, "siren:old", "2026-11-20", "15:00:00", "오래된 사고"),
            siren(base, "siren:morning", "2026-11-23", "09:00:00", "오전 사고"),
            siren(base, "siren:evening", "2026-11-23", "18:30:00", "저녁 사고"),
        ))
        bundle["evidence"] = records
        bundle["reports"]["M6"]["primary"] = [
            {**entry, "evidence_id": key, "title": record["title"]} for key, record in records.items()
        ]
        bundle["reports"]["M6"]["priorities"] = []
        incident = sections(render_daily_report(bundle, "M6"))["incident"]
        positions = [incident.index(title) for title in ("저녁 사고", "오전 사고", "오래된 사고")]

        self.assertEqual(positions, sorted(positions))

    def test_siren_links_open_the_frontend_detail_page_when_configured(self):
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["related_news"] = [{
            "title": "사다리 추락 보도", "source_url": "https://example.test/news", "relation_type": "RELATED_NEWS",
        }]
        payload["evidence"][INCIDENT]["similar_accidents"] = [{
            "siren_id": "11111111-1111-1111-1111-111111111111", "accident_date": "2026-10-01",
            "summary": "사다리 작업 중 추락", "source_url": "https://example.test/old-kosha",
        }]
        bundle = generate_daily_reports(payload, client=model_client(ENTRY))
        template = "https://app.example.test/sirens/{siren_id}"
        parts = sections(render_daily_report(bundle, "M6", siren_url=template))

        self.assertIn('href="https://app.example.test/sirens/example"', parts["incident"])
        self.assertIn('href="https://example.test/kosha"', parts["incident"])
        # 관련 보도와 최근 비슷한 사고는 별도 섹션 없이 그 사고 항목 안에 붙습니다(심층 분석이 없으면 '유사 사례' 행).
        self.assertNotIn('id="news-title"', "".join(parts.values()))
        entry = parts["incident"].split('<article id="incident-1"', 1)[1].split("</article>", 1)[0]
        self.assertIn('<dt>관련 보도</dt><dd class="report-source"><ul class="report-news-list"><li><a href="https://example.test/news"',
                      entry)
        self.assertIn('<dt>유사 사례</dt><dd><span class="report-sub-label">최근 비슷한 사고</span>', entry)
        self.assertIn('href="https://app.example.test/sirens/11111111-1111-1111-1111-111111111111"', entry)
        self.assertGreater(entry.index("<dt>근거</dt>"), entry.index("<dt>관련 보도</dt>"))

        default = sections(render_daily_report(bundle, "M6"))
        self.assertNotIn("app.example.test", "".join(default.values()))
        self.assertIn('href="https://example.test/old-kosha"', default["incident"])

    def test_standalone_accident_uses_the_incident_section_and_publisher_citation(self):
        payload = evidence_payload()
        record = payload["evidence"][INCIDENT]
        record.update(feed="NAVER_NEWS", source_url="https://example.test/publisher", prevention_measures=[])
        entry = {**ENTRY, "action_sources": [2], "priority": "none", "priority_line": ""}
        bundle = generate_daily_reports(payload, client=model_client(entry))

        part = sections(render_daily_report(bundle, "M6"))["incident"]

        self.assertIn(entry["title"], part)
        self.assertIn(f"보도 기사 · {record['title']}", part)
        self.assertIn('href="https://example.test/publisher"', part)

    def test_invalid_siren_url_template_is_rejected(self):
        self.assertIsNone(check_siren_url_template(""))

        for template in ("https://app.example.test/sirens", "javascript:alert({siren_id})", "/sirens/{siren_id}"):
            with self.assertRaises(ValueError):
                check_siren_url_template(template)


def shared_bundle():
    """M6 주 담당, M5 참조로 같은 사이렌이 배정되고 M6에 마감 알림이 있는 bundle입니다."""

    bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
    entry = bundle["reports"]["M6"]["primary"][0]
    bundle["reports"]["M5"] = {
        "name": "위험성평가", "primary": [], "review": [], "deadline_reminders": [], "priorities": [],
        "references": [{**entry, "title": "참조용 제목"}],
    }
    return bundle


class DeadlineTableTests(unittest.TestCase):
    def test_deadline_shows_the_date_without_time(self):
        payload = evidence_payload(section=None, reminder=True)
        payload["evidence"]["document:notice"]["deadline_time"] = "18:00"
        markup = render_daily_report(generate_daily_reports(payload), "M6")

        self.assertIn('<time datetime="2026-11-26">11. 26.</time>', markup)
        self.assertNotIn("18:00", markup)

    def test_review_candidate_deadline_is_listed_without_the_label(self):
        payload = evidence_payload(section=None, reminder=True)
        payload["reports"]["M6"]["deadline_reminders"][0]["routing_status"] = "review"
        bundle = generate_daily_reports(payload)

        markup = render_daily_report(bundle, "M6")
        deadlines = markup.split('id="deadline-title"', 1)[1].split('id="priority-title"', 1)[0]

        self.assertIn('id="deadline-1"', deadlines)
        self.assertNotIn("검토 후보", deadlines)


class CompanyIndexTests(unittest.TestCase):
    def test_shared_siren_uses_the_primary_summary_once(self):
        bundle = shared_bundle()
        reports = bundle["reports"]
        reports["M5"]["references"][0] = {**reports["M5"]["references"][0], "facts": "참조 분야만의 요약"}
        bundle["reports"] = {"M5": reports["M5"], "M6": reports["M6"]}
        markup = render_index(bundle)
        lead = reports["M6"]["primary"][0]

        self.assertEqual(markup.count(ENTRY["title"]), 1)
        self.assertIn(lead["facts"], markup)
        self.assertNotIn("참조 분야만의 요약", markup)
        self.assertIn('href="https://example.test/kosha"', markup)  # content_id가 없는 근거는 원문으로 엽니다.
        self.assertIn('id="siren-title">사이렌 <span>1건</span>', markup)

    def test_company_design_and_four_source_panels_are_separate_from_domain_reports(self):
        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]
        entries = bundle["reports"]["M6"]["primary"]

        for feed, title in (("NAVER_NEWS", "사고 기사"), ("NEWS_VERDICT", "판결 기사"),
                            ("MOEL_REVISION", "법령 개정"), ("MOEL_PRESS", "고용노동부 발표")):
            bundle["evidence"][feed] = {**record, "feed": feed}
            entries.append({**entries[0], "evidence_id": feed, "title": title})

        markup = render_index(bundle)
        panels = {}

        for code in ("siren", "news", "law", "moel"):
            fragment = markup.split(f'id="{code}-title"', 1)[1]
            panels[code] = fragment.split("</section>", 1)[0]

        self.assertIn("사고 기사", panels["news"])
        self.assertIn("판결 기사", panels["news"])
        self.assertIn("<span>2건</span>", panels["news"])
        self.assertIn('style="width: 100.00%"', panels["news"])
        self.assertIn('style="width: 50.00%"', panels["siren"])
        self.assertIn("법령 개정", panels["law"])
        self.assertIn("고용노동부 발표", panels["moel"])
        self.assertNotRegex(markup, r"\bM[1-7]\b")
        self.assertNotIn("먼저 확인", markup)
        self.assertNotIn("주요 마감일", markup)
        self.assertNotIn(".report-sheet", markup)
        self.assertIn("linear-gradient(100deg, var(--t-blue) 12%, #7622b1 56%, var(--t-red) 100%)", markup)
        self.assertIn('class="company-logo" src="data:image/svg+xml;base64,', markup)
        self.assertIn('alt="SK텔레콤"', markup)

        domain_markup = render_daily_report(bundle, "M6")
        self.assertIn("먼저 확인", domain_markup)
        self.assertIn("M6", domain_markup)
        self.assertNotIn(".company-panels", domain_markup)
        self.assertNotIn("company-logo", domain_markup)

    def test_empty_day_keeps_the_four_panels(self):
        markup = render_index(generate_daily_reports(evidence_payload(section=None)))

        for code in ("siren", "news", "law", "moel"):
            self.assertIn(f'id="{code}-title"', markup)

        self.assertEqual(markup.count("새 소식 없음"), 4)

    def test_company_shows_all_in_period_sirens_even_without_domain_assignments(self):
        payload = evidence_payload()
        base = payload["evidence"][INCIDENT]

        for index in range(3):
            key = f"siren:new-{index}"
            payload["evidence"][key] = {**base, "title": f"미배정 사고 {index}"}

        bundle = generate_daily_reports(payload, client=model_client(ENTRY))
        markup = render_index(bundle)
        sirens = markup.split('id="siren-title"', 1)[1].split("</section>", 1)[0]

        self.assertEqual(sirens.count("<h3>"), 4)
        self.assertIn("미배정 사고 2", sirens)

    def test_company_sirens_are_ordered_by_accident_date_and_time(self):
        payload = evidence_payload()
        base = payload["evidence"][INCIDENT]
        # 근거 ID 오름차순(a→c)과 사고 시각 최신순이 서로 다르도록 둡니다.
        for key, accident_date, accident_time, title in (
                ("siren:a", "2026-11-20", "15:00:00", "오래된 사고"),
                ("siren:b", "2026-11-23", "09:00:00", "오전 사고"),
                ("siren:c", "2026-11-23", "18:30:00", "저녁 사고")):
            payload["evidence"][key] = {**base, "title": title, "accident_date": accident_date,
                                        "accident_time": accident_time}

        markup = render_index(generate_daily_reports(payload, client=model_client(ENTRY)))
        sirens = markup.split('id="siren-title"', 1)[1].split("</section>", 1)[0]
        positions = [sirens.index(title) for title in ("저녁 사고", "오전 사고", "오래된 사고")]

        self.assertEqual(positions, sorted(positions))

    def test_company_siren_title_opens_service_detail_in_a_new_tab(self):
        bundle = shared_bundle()
        bundle["evidence"][INCIDENT]["source_image_url"] = "https://example.test/card.png"
        bundle["evidence"][INCIDENT]["content_id"] = 3674
        markup = render_index(bundle)

        self.assertIn('<a href="https://u2-3.skala-us.com/#news/SIREN/3674" '
                      'target="_blank" rel="noopener noreferrer">', markup)
        self.assertNotIn("https://example.test/card.png", markup)

    def test_company_siren_headlines_use_description_when_source_title_is_a_file_name(self):
        bundle = shared_bundle()
        source_title = "(261113)중대재해 발생 알림(1)_기타001"
        description = (
            "'26년 11월 12일(목) 10:12경 부산 부산진구 소재 대학교 내에서 "
            "재해자가 펌프실 옥상 낙엽 청소를 위해 이동 중 옥상 단부로 떨어져 사망."
        )
        base = bundle["evidence"][INCIDENT]
        expected = "펌프실 옥상 낙엽 청소 중 추락 사고"

        for assigned in (False, True):
            with self.subTest(assigned=assigned):
                bundle["evidence"]["siren:source-name"] = {**base, "title": source_title,
                                                          "description": description, "accident_type": "떨어짐"}
                primary = bundle["reports"]["M6"]["primary"]
                primary[:] = primary[:1]

                if assigned:
                    primary.append({**primary[0], "evidence_id": "siren:source-name", "title": source_title})

                markup = render_index(bundle)
                self.assertIn(expected + "</a></h3>", markup)
                self.assertNotIn(source_title, markup)
                self.assertIn(ENTRY["title"], markup)

    def test_company_sirens_show_accident_dates_and_complete_body_sentences_separately(self):
        bundle = shared_bundle()
        report = bundle["reports"]["M6"]
        record = bundle["evidence"][INCIDENT]
        record.update(accident_date="2026-11-23", accident_time="10:12:00")
        report["primary"][0]["facts"] = "'26년 11월 23일(월) 10:12경 작업자가 발판에서 떨어져 사망."
        bundle["evidence"]["siren:without-clock"] = {
            **record, "title": "옥상 청소 중 추락 사고", "accident_time": None,
            "description": "작업자가 옥상에서 떨어져 사망했다.",
        }

        markup = render_index(bundle)

        self.assertIn('class="company-accident-date">사고일 2026. 11. 23 10:12</span> 작업자가 발판에서 떨어져 사망했다.</p>', markup)
        self.assertIn('class="company-accident-date">사고일 2026. 11. 23</span> 작업자가 옥상에서 떨어져 사망했다.</p>', markup)
        self.assertNotIn("10:12경", markup)

    def test_company_list_keeps_the_summary_and_links_out_to_the_archive_for_details(self):
        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]
        record["source_image_url"] = "https://example.test/card.png"
        record["related_news"] = [{"source_url": "https://example.test/article", "title": "관련 사고 기사",
                                   "relation_type": "REPRESENTATIVE_NEWS"}]
        record["related_laws"] = [{"law_name": "산업안전보건기준에 관한 규칙", "article_number": "제44조",
                                   "source_url": "https://example.test/law", "basis": "related_work"}]
        record["content_id"] = 3674

        with patch.dict("os.environ", {"REPORT_ARCHIVE_URL": "https://app.example.test/#news"}):
            markup = render_index(bundle)

        self.assertNotIn('<img src="https://example.test/card.png"', markup)
        self.assertNotIn("관련 사고 기사 · 대표 기사", markup)
        self.assertNotIn("제44조 · 예방 참고", markup)
        self.assertIn(ENTRY["facts"], markup)
        self.assertEqual(markup.count('href="https://app.example.test/#news/SIREN/3674"'), 1)
        self.assertNotIn("전체 아카이빙", markup)

    def test_company_moel_press_keeps_only_safety_news(self):
        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]
        press = {**record, "feed": "MOEL_PRESS", "description": "보도자료 요약"}
        bundle["evidence"].update({
            "press:routed": {**press, "title": "중대재해 취약현장 일제 불시점검", "suggested_routes": ["GOV-PO"]},
            "press:title": {**press, "title": "겨울 배달 노동자 이륜차 안전 점검", "suggested_routes": []},
            "press:device": {**press, "title": "고소작업대 과부하방지장치 위법 개조 적발", "suggested_routes": []},
            "press:off": {**press, "title": "폴리텍대학 뿌리산업센터 개소", "suggested_routes": []},
            "press:insurance": {**press, "title": "일하는 사람의 든든한 사회안전매트", "suggested_routes": []},
            "press:audit": {**press, "title": "일터의 안전부터 공공의 책임을 위한 감사 협력", "suggested_routes": []},
            "press:legacy": {**press, "title": "예전 리포트의 보도자료"},
        })

        markup = render_index(bundle)

        for title in ("중대재해 취약현장 일제 불시점검", "겨울 배달 노동자 이륜차 안전 점검", "고소작업대 과부하방지장치 위법 개조 적발",
                      "예전 리포트의 보도자료"):
            self.assertIn(title, markup)
        for title in ("폴리텍대학 뿌리산업센터 개소", "일하는 사람의 든든한 사회안전매트", "공공의 책임을 위한 감사 협력"):
            self.assertNotIn(title, markup)

    def test_company_labels_all_four_law_publication_types(self):
        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]

        for index, (feed, kind) in enumerate((("MOEL_LAWMAKING", "입법"), ("MOEL_LAWMAKING", "행정"),
                                               ("MOEL_REVISION", None), ("MOEL_INSTRUCTION", None))):
            bundle["evidence"][str(index)] = {**record, "feed": feed, "notice_kind": kind}

        markup = render_index(bundle)

        for label in ("입법예고", "행정예고", "최근 제·개정", "훈령·예규·고시"):
            self.assertIn(f'<span class="company-kind">{label}</span>', markup)

    def test_index_siren_link_uses_the_frontend_template(self):
        bundle = shared_bundle()
        bundle["evidence"][INCIDENT]["content_id"] = 3674
        markup = render_index(bundle, siren_url="https://app.example.test/sirens/{siren_id}")

        # 사이렌 상세 규칙을 따로 설정했으면 그 규칙이 우선입니다.
        self.assertIn('href="https://app.example.test/sirens/example"', markup)
        self.assertNotIn("#news/SIREN/3674", markup)

    def test_company_titles_open_each_content_detail_by_type(self):
        """뉴스·법령·고용노동부·사이렌 제목이 모두 그 소식의 서비스 상세 주소로 연결됩니다."""

        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]
        record["content_id"] = 11
        bundle["evidence"].update({
            "document:news": {**record, "feed": "NAVER_NEWS", "title": "추락 사고 기사", "content_id": 22},
            "document:verdict": {**record, "feed": "NEWS_VERDICT", "title": "1심 판결 기사", "content_id": 23},
            "document:law": {**record, "feed": "MOEL_REVISION", "title": "기준규칙 개정", "content_id": 33},
            "document:notice": {**record, "feed": "MOEL_LAWMAKING", "notice_kind": "입법", "title": "시행령 입법예고",
                                "content_id": 34},
            "document:press": {**record, "feed": "MOEL_PRESS", "title": "중대재해 취약현장 일제 불시점검",
                               "suggested_routes": ["GOV-PO"], "content_id": 44},
            "document:investigation": {**record, "feed": "MOEL_ACCIDENT_INVESTIGATION", "title": "재해조사 보고서",
                                       "content_id": 45},
        })

        with patch.dict("os.environ", {"REPORT_ARCHIVE_URL": "https://app.example.test/#news/"}):
            markup = render_index(bundle)

        for path in ("SIREN/11", "NEWS/22", "NEWS/23", "LAW/33", "LAW/34", "MOEL/44", "MOEL/45"):
            self.assertIn(f'href="https://app.example.test/#news/{path}"', markup)
        self.assertNotIn('href="https://app.example.test/#news/"', markup)
        self.assertNotIn('href="https://app.example.test/#news"', markup)

    def test_company_title_without_a_usable_content_id_falls_back_to_the_original(self):
        bundle = shared_bundle()
        record = bundle["evidence"][INCIDENT]
        bundle["evidence"].update({
            "document:none": {**record, "feed": "NAVER_NEWS", "title": "번호 없는 기사", "content_id": None,
                              "source_url": "https://example.test/article"},
            "document:text": {**record, "feed": "NAVER_NEWS", "title": "문자 번호 기사", "content_id": "7",
                              "source_url": "https://example.test/text"},
            "document:bool": {**record, "feed": "NAVER_NEWS", "title": "참거짓 번호 기사", "content_id": True,
                              "source_url": "https://example.test/bool"},
            "document:unsafe": {**record, "feed": "NAVER_NEWS", "title": "위험한 원문 기사", "content_id": 0,
                                "source_url": "javascript:alert(1)"},
        })

        markup = render_index(bundle)

        for url in ("https://example.test/article", "https://example.test/text", "https://example.test/bool"):
            self.assertIn(f'href="{url}"', markup)
        self.assertNotIn("javascript:", markup)
        # 원문도 쓸 수 없으면 예전처럼 수집 소식 화면으로 보냅니다.
        self.assertIn('href="https://u2-3.skala-us.com/#news"', markup)
        self.assertNotIn("#news/NEWS/", markup)


if __name__ == "__main__":
    unittest.main()
