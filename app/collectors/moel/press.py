import re
from urllib.parse import urljoin, urlparse, parse_qs

from bs4 import BeautifulSoup

from app.collectors.html import body_text
from app.collectors.moel.client import fetch_html


URL = "https://www.moel.go.kr/news/enews/report/enewsList.do"
BODY_SELECTOR = "div.b_content.news_content"
INITIAL_PAGES = 10
MIN_PAGES = 2


def get_id(url: str, key: str):
    query = parse_qs(urlparse(url).query)

    return query.get(key, [None])[0]


def parse_article(row):
    columns = row.find_all("td")

    if len(columns) < 4:
        raise ValueError("목록 컬럼이 부족합니다.")

    link = columns[1].find("a")

    if not link or not link.get("href"):
        raise ValueError("상세 페이지 링크가 없습니다.")

    title = columns[1].get_text(" ", strip=True)
    date = columns[3].get_text(strip=True).replace(".", "-")

    detail_url = urljoin(URL, link["href"])
    news_seq = get_id(detail_url, "news_seq")

    if not news_seq:
        raise ValueError("게시물 ID가 없습니다.")

    return collect_press_detail(detail_url, title, date)


def collect_press_detail(detail_url: str, title=None, date=None):
    news_seq = get_id(detail_url, "news_seq")

    if not news_seq or not news_seq.isdigit():
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    detail_html = fetch_html(detail_url)
    detail_soup = BeautifulSoup(detail_html, "html.parser")

    # 목록 밖의 실패 건은 상세 페이지의 제목과 등록일로 다시 수집
    metadata = {}

    for label in detail_soup.find_all("dt"):
        value = label.find_next_sibling("dd")

        if value is not None:
            metadata[label.get_text(strip=True)] = value.get_text(" ", strip=True)

    title = metadata.get("제목") or title
    date = metadata.get("등록일") or date

    if not title or not date:
        raise ValueError(f"제목 또는 등록일을 찾지 못했습니다: {detail_url}")

    date = date.strip().replace(".", "-")

    content = detail_soup.select_one(BODY_SELECTOR)

    if not content:
        raise ValueError(f"본문 영역을 찾지 못했습니다: {detail_url}")

    attachments = []
    seen_files = set()

    for a in detail_soup.find_all("a"):
        filename = a.get_text(" ", strip=True)
        href = a.get("href")

        if not href or not filename.lower().endswith(
            (".pdf", ".hwpx", ".hwp")
        ):
            continue

        file_url = urljoin(detail_url, href)
        file_seq = get_id(file_url, "file_seq")

        if not file_seq:
            raise ValueError(
                f"첨부파일 ID가 없습니다: {file_url}"
            )

        if file_seq in seen_files:
            continue

        seen_files.add(file_seq)

        attachments.append({
            "external_file_key": str(file_seq),
            "original_filename": filename,
            "source_url": file_url,
        })

    return {
        "external_id": str(news_seq),
        "title": title,
        "published_date": date,
        "source_url": detail_url,
        "body_text": body_text(content),
        "attachments": attachments,
        "_html": detail_html,
    }


def list_date(row):
    """목록 행의 등록일(YYYY-MM-DD)입니다. 읽을 수 없으면 None입니다."""

    columns = row.find_all("td")
    text = columns[3].get_text(strip=True).replace(".", "-") if len(columns) >= 4 else ""
    return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None


def iter_press_pages(known_ids=None, max_pages=None, *, since=None, skip_ids=()):
    """보도자료 목록을 페이지마다 (수집한 글, 실패) 묶음으로 돌려줍니다.

    since(YYYY-MM-DD)를 주면 과거 수집입니다. 이미 받은 글(skip_ids)은 상세 페이지를 받지 않고 건너뛰며,
    등록일이 since보다 오래된 행만 남은 페이지에서 멈춥니다. 증분 수집의 '이전 수집 지점에서 멈춤'은 쓰지 않습니다.
    """

    known_ids = set(known_ids or [])
    skip_ids = set(skip_ids)

    # 첫 수집은 최근 열 페이지부터 시작
    # 이후에는 최소 두 페이지를 확인하고 이전 수집 지점까지 내려갑니다
    if max_pages is None and not known_ids and since is None:
        max_pages = INITIAL_PAGES

    page = 1
    seen_ids = set()

    while max_pages is None or page <= max_pages:
        page_url = URL if page == 1 else f"{URL}?pageIndex={page}"
        html = fetch_html(page_url)
        soup = BeautifulSoup(html, "html.parser")
        rows = soup.select("table tbody tr")

        if not rows:
            raise ValueError(f"보도자료 목록을 찾지 못했습니다: {page}페이지")

        articles = []
        failures = []
        page_ids = set()
        skipped = 0
        older = 0
        dated = 0

        for index, row in enumerate(rows, start=1):
            link = row.find("a", href=True)
            detail_url = urljoin(URL, link["href"]) if link else None
            news_seq = get_id(detail_url, "news_seq") if detail_url else None

            if news_seq:
                page_ids.add(news_seq)

                if news_seq in seen_ids:
                    continue

                seen_ids.add(news_seq)

            if since is not None:
                day = list_date(row)
                dated += day is not None

                # 과거 수집은 기간 밖 행과 이미 받은 글의 상세 페이지를 받지 않습니다.
                if day is not None and day < since:
                    older += 1
                    continue

                if news_seq in skip_ids:
                    skipped += 1
                    continue

            try:
                articles.append(parse_article(row))

            except Exception as error:
                failures.append({
                    "external_id": news_seq,
                    "source_url": detail_url,
                    "page": page,
                    "row_index": index,
                    "error": str(error),
                })

        if page_ids and not articles and not failures and not skipped and not older:
            raise ValueError("같은 목록이 반복되어 페이지 이동을 중단했습니다.")

        yield articles, failures

        if since is not None:
            # 등록일을 읽은 이 페이지의 새 행이 모두 기간 밖이면(목록은 최신순) 더 내려가지 않습니다.
            # 앞 페이지에서 본 중복 행과 등록일을 못 읽은 행은 판단에서 뺍니다.
            if dated and older == dated:
                return
        elif page >= MIN_PAGES and page_ids and page_ids.issubset(known_ids):
            return

        next_pages = []

        for link in soup.find_all("a", href=True):
            value = get_id(urljoin(URL, link["href"]), "pageIndex")

            if value and value.isdigit():
                next_pages.append(int(value))

        if not any(value > page for value in next_pages):
            return

        page += 1


def collect_press_list(known_ids=None, max_pages=None):
    articles = []
    failures = []

    for page_articles, page_failures in iter_press_pages(known_ids, max_pages):
        articles.extend(page_articles)
        failures.extend(page_failures)

    return articles, failures
