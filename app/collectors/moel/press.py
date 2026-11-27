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


def iter_press_pages(known_ids=None, max_pages=None):
    known_ids = set(known_ids or [])

    # 첫 수집은 최근 열 페이지부터 시작
    # 이후에는 최소 두 페이지를 확인하고 이전 수집 지점까지 내려갑니다
    if max_pages is None and not known_ids:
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

        for index, row in enumerate(rows, start=1):
            link = row.find("a", href=True)
            detail_url = urljoin(URL, link["href"]) if link else None
            news_seq = get_id(detail_url, "news_seq") if detail_url else None

            if news_seq:
                page_ids.add(news_seq)

                if news_seq in seen_ids:
                    continue

                seen_ids.add(news_seq)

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

        if page_ids and not articles and not failures:
            raise ValueError("같은 목록이 반복되어 페이지 이동을 중단했습니다.")

        yield articles, failures

        if page >= MIN_PAGES and page_ids and page_ids.issubset(known_ids):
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
