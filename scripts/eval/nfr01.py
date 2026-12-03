"""NFR-01 AI 결과 품질 평가.

prepare: DB에서 평가 대상을 뽑아 정답 세트 양식(사람이 채움)과 시스템 출력(predictions)을 만듭니다. DB는 읽기만 합니다.
         01 OCR·05 검색은 사이렌 100건, 02 담당 추천은 소식 35건입니다.
score:   채운 정답 세트와 시스템 출력을 비교해 01(OCR)·02(담당 추천)·05(검색)를 계산하고,
         저장된 에이전트 결과의 근거·숫자를 다시 검사해 06(생성 품질 자동 검사)을 계산합니다.

    python -B -m scripts.eval.nfr01 prepare --out data/eval/nfr01
    python -B -m scripts.eval.nfr01 score --dir data/eval/nfr01
"""
import argparse
import csv
import glob
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.agents.writing import INTERNAL_METADATA, LABEL_FIELDS, source_numbers, unsupported_numbers
from app.paths import ENV_FILE
from app.reports.daily.evidence import collect_evidence, load_routing
from app.reports.daily.similar_accidents import read_similar_accidents

DOMAINS = ("M1", "M2", "M3", "M4", "M5", "M6", "M7")
BASE_SIRENS = 30
SIREN_COUNT = 100
SIMILAR_SIRENS = 100
PER_DOMAIN = 5
ROUTING_START, ROUTING_END = date(2026, 1, 1), date(2026, 11, 28)
SAMPLE_SEED = "nfr01"
OCR_FIELDS = ("업종", "재해유형", "사고일시", "배포일시")
TEXT_FIELDS = ("사고내용", "예방대책")
ELEMENTS = ("일시", "장소", "작업", "경위", "피해")
CONTENT_ELEMENTS = ELEMENTS[1:]
MEASURE_MARKS = ("있음", "틀림", "누락", "추가")
LAW_BASES = ("source_citation", "related_work")
TARGETS = {
    "01_categorical": 0.95, "01_text": 0.90, "02_primary": 0.90, "02_reference": 0.80,
    "05_similar_precision": 0.80, "05_law_precision": 0.60, "05_law_hit": 0.90,
}
SAFETY_WORDS = ("안전", "재해", "산재", "중대", "사고", "위험", "보건", "화학", "질병", "감독", "폭염", "한파")
REVIEW_COLUMNS = ("작성자", "확인자", "작성일", "메모")


def connect():
    load_dotenv(ENV_FILE)
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL이 설정되지 않았습니다.")
    return psycopg.connect(url, connect_timeout=5, autocommit=True)


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def write_gold(path, header, rows):
    """정답 파일은 사람이 채운 값이 지워지지 않도록 이미 있으면 다시 쓰지 않습니다."""

    if path.exists():
        print(f"정답 파일이 있어 그대로 둡니다: {path}", file=sys.stderr)
        return
    write_csv(path, header, rows)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def joined(when, at):
    return f"{when} {str(at)[:5]}".strip() if when else ""


# ───────────── prepare ─────────────

def ordered_sirens(cur):
    cur.execute(
        """
        SELECT s.id, s.content_id, s.published_date, s.published_time, s.accident_date, s.accident_time, s.region,
               s.industry, t.name AS accident_type, s.cause_object, s.description, s.prevention_measures,
               s.source_image_url
        FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE s.embedding IS NOT NULL AND s.source_image_url ~* '^https?://'
        ORDER BY md5(s.id::text || %(seed)s)
        """,
        {"seed": SAMPLE_SEED},
    )
    return cur.fetchall()


def card_readable(url):
    """정답은 카드 원본을 보고 적으므로, 카드 파일을 내려받을 수 없는(빈 파일) 사이렌은 표본에 넣지 않습니다."""

    try:
        response = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    except requests.RequestException:
        return False
    return response.ok and len(response.content) > 5000


def sample_sirens(rows, readable=card_readable):
    """md5 순서 앞 30건에, 재해유형 비율이 전체와 같도록 유형별 건수를 맞춘 70건을 같은 순서로 더합니다.

    더한 70건 중 카드를 내려받을 수 없는 사이렌은 같은 재해유형의 다음 순서 사이렌으로 바꿉니다.
    """

    base, pool = rows[:BASE_SIRENS], rows[BASE_SIRENS:]
    share = Counter(row["accident_type"] for row in rows)
    need = Counter({kind: max(0, round(count / len(rows) * SIREN_COUNT) - sum(row["accident_type"] == kind for row in base))
                    for kind, count in share.items()})
    picked = []
    for row in pool:
        if need[row["accident_type"]] > 0:
            picked.append(row)
            need[row["accident_type"]] -= 1
    picked += [row for row in pool if row not in picked][:max(0, SIREN_COUNT - BASE_SIRENS - len(picked))]
    picked = picked[:SIREN_COUNT - BASE_SIRENS]
    used = {row["id"] for row in base + picked}
    for index, row in enumerate(picked):
        if readable(row["source_image_url"]):
            continue
        for other in pool:
            if other["id"] not in used and other["accident_type"] == row["accident_type"] and readable(other["source_image_url"]):
                picked[index] = other
                used.add(other["id"])
                break
    return sorted(base + picked, key=lambda row: (row["published_date"], str(row["id"])))


def prepare_ocr(out, sirens):
    write_csv(out / "01_ocr_predictions.csv",
              ["siren_id", "게시일", "카드 원본", *OCR_FIELDS, *TEXT_FIELDS],
              [[row["id"], row["published_date"], row["source_image_url"], row["industry"] or "",
                row["accident_type"] or "", joined(row["accident_date"], row["accident_time"]),
                joined(row["published_date"], row["published_time"]), row["description"] or "",
                row["prevention_measures"] or ""] for row in sirens])
    # 사고 내용은 5요소마다 맞음·틀림·누락, 예방대책은 정답 항목마다 있음·틀림·누락과 정답에 없는 시스템 항목(추가)의 수를 적습니다.
    header = ["siren_id", "게시일", "카드 원본", *(f"정답_{name}" for name in OCR_FIELDS),
              *(f"정답_{name}" for name in CONTENT_ELEMENTS), "정답_예방대책(;구분)",
              *(f"판정_{name}" for name in ELEMENTS), *(f"예방대책_{mark}" for mark in MEASURE_MARKS), *REVIEW_COLUMNS]
    write_gold(out / "01_ocr_gold.csv", header,
              [[row["id"], row["published_date"], row["source_image_url"], *[""] * (len(header) - 3)] for row in sirens])


def similar_seeds(cur, rows, sirens):
    """표본 사이렌 중 유사 사고가 연결된 사이렌에, md5 순서로 연결이 있는 사이렌을 더해 100건을 채웁니다.

    유사 사고는 사이렌마다 그 게시일 이전 사고에서 찾습니다(리포트가 그날 찾는 조건과 같음).
    """

    def links(row):
        seed = {"siren_id": row["id"], "description": row["description"], "region": row["region"],
                "cause_object": row["cause_object"], "accident_type": row["accident_type"]}
        return read_similar_accidents(cur, [seed], row["published_date"]).get(row["id"], [])

    sample = {row["id"] for row in sirens}
    chosen = [(row, found) for row in sirens if (found := links(row))]
    for row in rows:
        if len(chosen) >= SIMILAR_SIRENS:
            break
        if row["id"] not in sample and (found := links(row)):
            chosen.append((row, found))
    return chosen


def prepare_search(out, connection, rows, sirens):
    predictions, gold = [], []

    with connection.cursor(row_factory=dict_row) as cur:
        # 법령: 서비스가 사이렌 상세에 보여 주는 조문 연결(게시글 인용·적용 조문) 전부를 행마다 판정합니다.
        cur.execute(
            """
            SELECT s.id AS siren_id, l.law_name, a.article_number, a.article_title
            FROM public.sirens s
            JOIN public.content_law_article link ON link.content_id = s.content_id
            JOIN public.law_articles a ON a.id = link.law_article_id
            JOIN LATERAL (
                SELECT laws.law_name FROM public.law_versions v JOIN public.laws laws USING (law_id)
                WHERE v.law_key = a.law_key LIMIT 1
            ) l ON true
            WHERE s.id = ANY(%s::uuid[]) AND to_jsonb(link)->>'relation_basis' = ANY(%s)
            ORDER BY s.id, l.law_name, a.article_order
            """,
            ([row["id"] for row in sirens], list(LAW_BASES)),
        )
        laws = defaultdict(list)
        for law in cur.fetchall():
            laws[law["siren_id"]].append(law)
        similar = similar_seeds(cur, rows, sirens)

    for row in sirens:
        summary = norm(row["description"])[:200]
        for rank, law in enumerate(laws[row["id"]], 1):
            article = f"{law['law_name']} {law['article_number']}"
            predictions.append([row["id"], "법령", rank, article, law["article_title"] or ""])
            gold.append([row["id"], "법령", article, summary, "", *[""] * 4])
        if not laws[row["id"]]:
            gold.append([row["id"], "법령", "", summary, "", *[""] * 3, "연결 조문 없음"])

    for row, items in similar:
        for rank, item in enumerate(items, 1):
            predictions.append([row["id"], "유사사고", rank, item["siren_id"], item["summary"]])
            gold.append([row["id"], "유사사고", item["siren_id"], item["summary"], "", *[""] * 4])

    write_csv(out / "05_search_predictions.csv", ["siren_id", "종류", "순위", "결과", "제목·요약"], predictions)
    write_gold(out / "05_search_gold.csv",
              ["siren_id", "종류", "대상", "사고 내용·유사 사고 요약", "정답(Y/N)", *REVIEW_COLUMNS], gold)


def prepare_routing(out, connection):
    config = load_routing()
    evidence = collect_evidence(connection, config, list(DOMAINS), ROUTING_START, ROUTING_END, ROUTING_END, daily=False)
    roles = defaultdict(lambda: {"primary": [], "references": [], "review": []})

    for domain in DOMAINS:
        for role in ("primary", "references", "review"):
            for item in evidence["reports"][domain][role]:
                roles[item["evidence_id"]][role].append(domain)

    chosen, notes = [], {}
    for domain in DOMAINS:
        picked = 0
        for role in ("primary", "references", "review"):
            for key in sorted(roles, key=lambda key: str(evidence["evidence"][key].get("published_date"))):
                if picked == PER_DOMAIN:
                    break
                if domain in roles[key][role] and key not in chosen:
                    chosen.append(key)
                    notes[key] = f"{domain} {role}"
                    picked += 1
        if picked < PER_DOMAIN:
            notes[f"부족:{domain}"] = PER_DOMAIN - picked

    # 시스템이 어느 분야에도 넣지 않은 소식으로 35건을 채웁니다. 정답 작성자가 분야를 정하므로 놓친 배정도 평가됩니다.
    # 안전보건과 무관한 고용 소식은 정답 분야가 없으므로 제목에 안전보건 단어가 있는 소식만 후보로 둡니다.
    spare = sorted((key for key in evidence["unclassified"] if key not in chosen
                    and any(word in evidence["evidence"][key]["title"] for word in SAFETY_WORDS)),
                   key=lambda key: (str(evidence["evidence"][key].get("published_date")), key), reverse=True)
    for key in spare[:PER_DOMAIN * len(DOMAINS) - len(chosen)]:
        chosen.append(key)
        notes[key] = "미배정"

    write_csv(out / "02_routing_predictions.csv",
              ["evidence_id", "피드", "게시일", "제목", "시스템 주 담당", "시스템 참조", "검토 후보", "선정 이유"],
              [[key, evidence["evidence"][key]["feed"], evidence["evidence"][key].get("published_date"),
                evidence["evidence"][key]["title"], ";".join(roles[key]["primary"]),
                ";".join(roles[key]["references"]), ";".join(roles[key]["review"]), notes[key]] for key in chosen])
    write_gold(out / "02_routing_gold.csv",
              ["evidence_id", "피드", "게시일", "제목", "원문", "정답_주 담당", "정답_참조 담당(;구분)", *REVIEW_COLUMNS],
              [[key, evidence["evidence"][key]["feed"], evidence["evidence"][key].get("published_date"),
                evidence["evidence"][key]["title"], evidence["evidence"][key].get("source_url"), "", "", *[""] * 4]
               for key in chosen])
    return {key: value for key, value in notes.items() if key.startswith("부족:")}


def prepare_human_review(out):
    write_gold(out / "06_human_review.csv",
              ["보고서(발행일·사고)", "평가자", "사실 정확성(1~5)", "업무 유용성(1~5)", "읽기 쉬움(1~5)", "사실 틀린 문장 수", "메모"],
              [[f"보고서 {index:02d}", reviewer, "", "", "", "", ""] for index in range(1, 21) for reviewer in ("평가자 1", "평가자 2")])


def prepare(out, only=None):
    """only를 주면 그 단계(ocr·search·routing·review)만 다시 만듭니다. 이미 있는 정답 파일은 덮어쓰지 않습니다."""

    out.mkdir(parents=True, exist_ok=True)
    short, sirens = None, []
    if only != "review":
        with connect() as connection:
            # 표본(카드 확인에 HTTP 요청)은 OCR·검색 정답을 만들 때만 뽑습니다.
            if only in (None, "ocr", "search"):
                with connection.cursor(row_factory=dict_row) as cur:
                    rows = ordered_sirens(cur)
                sirens = sample_sirens(rows)
            if only in (None, "ocr"):
                prepare_ocr(out, sirens)
            if only in (None, "search"):
                prepare_search(out, connection, rows, sirens)
            if only in (None, "routing"):
                short = prepare_routing(out, connection)
    if only in (None, "review"):
        prepare_human_review(out)
    print(json.dumps({"sirens": len(sirens), "routing_shortage": short}, ensure_ascii=False))


# ───────────── score ─────────────

def ratio(hit, total):
    return {"hit": hit, "total": total, "rate": round(hit / total, 4) if total else None}


def norm(value):
    return " ".join((value or "").split())


def count(row, mark):
    """예방대책 칸의 건수입니다. 비었거나 공백만 있으면 0입니다."""

    return int(norm(row[f"예방대책_{mark}"]) or 0)


def score_ocr(folder):
    gold = {row["siren_id"]: row for row in read_csv(folder / "01_ocr_gold.csv")}
    pred = {row["siren_id"]: row for row in read_csv(folder / "01_ocr_predictions.csv")}
    filled = [key for key, row in gold.items() if all(norm(row[f"정답_{name}"]) for name in OCR_FIELDS)]
    result = {"filled": len(filled), "total": len(gold), "fields": {}, "wrong": []}

    for name in OCR_FIELDS:
        hit = sum(norm(gold[key][f"정답_{name}"]) == norm(pred[key][name]) for key in filled)
        result["fields"][name] = ratio(hit, len(filled))
        result["wrong"] += [{"siren_id": key, "field": name, "gold": gold[key][f"정답_{name}"], "system": pred[key][name]}
                            for key in filled if norm(gold[key][f"정답_{name}"]) != norm(pred[key][name])]
    # 사고 내용: 장소·작업·경위·피해가 모두 '맞음'인 사이렌 비율(사고 일시는 위에서 따로 채점).
    judged = [row for row in gold.values() if all(norm(row[f"판정_{name}"]) for name in CONTENT_ELEMENTS)]
    result["fields"]["사고내용"] = ratio(
        sum(all(norm(row[f"판정_{name}"]) == "맞음" for name in CONTENT_ELEMENTS) for row in judged), len(judged))
    result["elements"] = {name: ratio(sum(norm(row[f"판정_{name}"]) == "맞음" for row in gold.values()),
                                      sum(bool(norm(row[f"판정_{name}"])) for row in gold.values())) for name in ELEMENTS}
    result["wrong"] += [{"siren_id": key, "field": name, "judgement": norm(row[f"판정_{name}"]), "memo": row["메모"]}
                        for key, row in gold.items() for name in ELEMENTS if norm(row[f"판정_{name}"]) not in ("", "맞음")]
    # 예방대책: 정답 항목이 빠짐없이(틀림·누락 0) 들어 있는 사이렌 비율. 정답에 없는 시스템 항목(추가)은 따로 셉니다.
    measured = [row for row in gold.values() if any(norm(row[f"예방대책_{mark}"]) for mark in MEASURE_MARKS)]
    result["fields"]["예방대책"] = ratio(
        sum(not count(row, "틀림") and not count(row, "누락") for row in measured), len(measured))
    counts = {mark: sum(count(row, mark) for row in gold.values()) for mark in MEASURE_MARKS}
    result["measures"] = counts
    result["wrong"] += [{"siren_id": key, "field": "예방대책", "missing": count(row, "누락"),
                         "incorrect": count(row, "틀림"), "memo": row["메모"]}
                        for key, row in gold.items() if count(row, "누락") or count(row, "틀림")]
    return result


def domains(value):
    return {part.strip().upper() for part in (value or "").replace(",", ";").split(";") if part.strip()}


def score_routing(folder):
    gold = [row for row in read_csv(folder / "02_routing_gold.csv") if norm(row["정답_주 담당"])]
    pred = {row["evidence_id"]: row for row in read_csv(folder / "02_routing_predictions.csv")}
    primary_hit, wrong, with_refs, ref_hit = 0, [], 0, 0

    for row in gold:
        system = pred[row["evidence_id"]]
        system_primary = domains(system["시스템 주 담당"])
        if norm(row["정답_주 담당"]).upper() in system_primary:
            primary_hit += 1
        else:
            wrong.append({"evidence_id": row["evidence_id"], "title": row["제목"], "gold": row["정답_주 담당"],
                          "system": system["시스템 주 담당"]})
        expected = domains(row["정답_참조 담당(;구분)"])
        if expected:
            with_refs += 1
            ref_hit += expected <= system_primary | domains(system["시스템 참조"])

    return {"filled": len(gold), "primary": ratio(primary_hit, len(gold)),
            "reference": ratio(ref_hit, with_refs), "wrong": wrong}


def score_search(folder):
    gold = read_csv(folder / "05_search_gold.csv")
    marked = [row for row in gold if norm(row["정답(Y/N)"]).upper() in ("Y", "N")]
    similar = [row for row in marked if row["종류"] == "유사사고"]
    laws = [row for row in marked if row["종류"] == "법령"]
    # 분모는 채점을 마친 사이렌입니다: 조문을 Y/N으로 판정했거나, 연결 조문이 없는(대상 빈칸) 사이렌은 정답 조문 0개로 셉니다.
    law_sirens = sorted({row["siren_id"] for row in gold if row["종류"] == "법령"
                         and (not norm(row["대상"]) or norm(row["정답(Y/N)"]).upper() in ("Y", "N"))})
    found = {key for key in law_sirens if any(row["siren_id"] == key and norm(row["정답(Y/N)"]).upper() == "Y" for row in laws)}
    return {
        "similar_sirens": len({row["siren_id"] for row in similar}),
        "similar_precision": ratio(sum(norm(row["정답(Y/N)"]).upper() == "Y" for row in similar), len(similar)),
        "law_sirens": len(law_sirens),
        "law_precision": ratio(sum(norm(row["정답(Y/N)"]).upper() == "Y" for row in laws), len(laws)),
        "law_hit": ratio(len(found), len(law_sirens)),
        "law_miss": [key for key in law_sirens if key not in found],
        "law_wrong": [{"siren_id": row["siren_id"], "article": row["대상"], "memo": row["메모"]}
                      for row in laws if norm(row["정답(Y/N)"]).upper() == "N"],
    }


def cited_items(node, path=""):
    """근거 ID를 단 결과 항목을 찾습니다. 화면에 싣지 않는 gaps와 버린 문장(dropped)은 뺍니다."""

    if isinstance(node, dict):
        if isinstance(node.get("evidence_ids"), list):
            yield path, node
            return
        for key, value in node.items():
            if key not in ("gaps", "dropped", "trace", "evidence", "statistics", "patterns", "investigation"):
                yield from cited_items(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for value in node:
            yield from cited_items(value, path)


def item_text(item):
    return " ".join(str(value) for key, value in item.items()
                    if key != "evidence_ids" and key not in LABEL_FIELDS and isinstance(value, str))


def check_record(output, evidence):
    index = {entry["evidence_id"]: entry for entry in evidence}
    counts = {"items": 0, "no_evidence": 0, "unknown_evidence": 0, "unsupported_number": 0}
    problems = []

    for path, item in cited_items(output):
        counts["items"] += 1
        ids = item["evidence_ids"]
        if not ids:
            counts["no_evidence"] += 1
            problems.append({"path": path, "problem": "근거 없음", "text": item_text(item)[:120]})
            continue
        missing = [key for key in ids if key not in index]
        if missing:
            counts["unknown_evidence"] += 1
            problems.append({"path": path, "problem": f"없는 근거 {missing}", "text": item_text(item)[:120]})
            continue
        cited = set()
        for key in ids:
            source = index[key]
            facts = " ".join(str(value) for name, value in (source.get("metadata") or {}).items()
                             if name not in INTERNAL_METADATA and value is not None)
            cited |= source_numbers(f"{source.get('title') or ''} {source.get('text') or ''} {facts}")
        numbers = unsupported_numbers(item_text(item), cited)
        if numbers:
            counts["unsupported_number"] += 1
            problems.append({"path": path, "problem": f"근거에 없는 숫자 {numbers}", "text": item_text(item)[:120]})
    return counts, problems


def score_generation(root, folder):
    totals = defaultdict(int)
    sources, problems = [], []

    for path in sorted(glob.glob(str(root / "data/reports/daily/*/analyses.json"))):
        data = json.loads(Path(path).read_text())
        for key, record in data["analyses"].items():
            output = {name: value for name, value in record.items() if name in ("analysis", "briefing")}
            counts, found = check_record(output, record["trace"]["evidence"])
            sources.append({"source": f"{Path(path).parent.name}/{key}", "agent": record["agent"], **counts})
            problems += [{"source": f"{Path(path).parent.name}/{key}", **item} for item in found]

    for path in sorted(glob.glob(str(root / "output/agent-case-*.json"))):
        data = json.loads(Path(path).read_text())
        evidence = list(data["evidence"].values()) if isinstance(data["evidence"], dict) else data["evidence"]
        counts, found = check_record({"report": data["report"]}, evidence)
        sources.append({"source": Path(path).name, "agent": "incident_report", **counts})
        problems += [{"source": Path(path).name, **item} for item in found]

    for row in sources:
        for name in ("items", "no_evidence", "unknown_evidence", "unsupported_number"):
            totals[name] += row[name]

    human = read_csv(folder / "06_human_review.csv") if (folder / "06_human_review.csv").exists() else []
    scored = [row for row in human if norm(row["사실 정확성(1~5)"])]
    averages = {name: round(sum(float(row[name]) for row in scored) / len(scored), 2) if scored else None
                for name in ("사실 정확성(1~5)", "업무 유용성(1~5)", "읽기 쉬움(1~5)")}
    return {"records": len(sources), **totals, "by_source": sources, "problems": problems,
            "human_scored": len(scored), "human_averages": averages}


def score(folder):
    root = Path(__file__).resolve().parents[2]
    result = {
        "01_ocr": score_ocr(folder),
        "02_routing": score_routing(folder),
        "05_search": score_search(folder),
        "06_generation": score_generation(root, folder),
        "targets": TARGETS,
    }
    (folder / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "06_generation"}
                     | {"06_generation": {k: v for k, v in result["06_generation"].items() if k not in ("by_source",)}},
                     ensure_ascii=False, indent=2, default=str))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--out", type=Path, required=True)
    prepare_parser.add_argument("--only", choices=("ocr", "search", "routing", "review"))
    sub.add_parser("score").add_argument("--dir", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "prepare":
        prepare(args.out, args.only)
    else:
        score(args.dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
