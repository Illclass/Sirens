"""언론사 공개 원문에서 본문과 발행일을 메모리로 읽습니다."""
import ipaddress
import json
import socket
from datetime import date
from http.client import HTTPException, HTTPSConnection
from time import monotonic
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag


MAX_BYTES = 2_500_000
BODY_SELECTORS = (
    "#article-view-content-div", "[itemprop=articleBody]", "#articleBody",
    "#articleBodyContents", "#dic_area", "#article_body", "#textinput", ".article-body",
    ".article_body", ".articlebody", ".article-text", ".article_view",
    ".article_txt", ".news_article", "#news_body_area", "#news_body",
    "#CmAdContent", ".article-content", ".article_content", ".story-news",
    "section.news_txt_cont", "#viewContent", "#article_main.viewSection",
    "article .break-words.content", ".glores-A-news-view-cont",
    "article",
)
BLOCK_TAGS = {"br", "div", "h1", "h2", "h3", "li", "p", "section"}


class PublicHTTPSConnection(HTTPSConnection):
    def connect(self):
        # 실제 연결도 검증된 주소를 사용해 DNS 응답이 바뀌어도 사설망에 접속하지 않습니다.
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        ips = [ipaddress.ip_address(entry[4][0]) for entry in addresses]
        if not ips or not all(ip.is_global and not ip.is_multicast for ip in ips):
            raise OSError("공개 웹 주소가 아닙니다.")
        address = next((ip for ip in ips if ip.version == 4), ips[0])
        sock = socket.create_connection((str(address), self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except OSError:
            sock.close()
            raise


def parse_article(html):
    soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
    published = None
    for tag in soup.select('meta[property="article:published_time"], meta[itemprop="datePublished"], '
                           'meta[name="datePublished"], meta[name="pubdate"], time[datetime]'):
        stamp = tag.get("content") or tag.get("datetime") or ""
        try:
            published = date.fromisoformat(stamp[:10])
            break
        except ValueError:
            continue

    structured_body = ""
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, RecursionError):
            continue

        entries = data if isinstance(data, list) else [data]

        for entry in entries:
            if not isinstance(entry, dict):
                continue

            graph = entry.get("@graph", [])

            for article in [entry, *(graph if isinstance(graph, list) else [])]:
                if not isinstance(article, dict):
                    continue

                kinds = article.get("@type", [])
                kinds = [kinds] if isinstance(kinds, str) else kinds

                if not isinstance(kinds, list) or not any(
                    kind in ("NewsArticle", "Article", "ReportageNewsArticle") for kind in kinds
                ):
                    continue

                stamp = article.get("datePublished")

                if published is None and isinstance(stamp, str):
                    try:
                        published = date.fromisoformat(stamp[:10])
                    except ValueError:
                        pass

                body = article.get("articleBody")

                if isinstance(body, str) and len(body.strip()) >= 40:
                    structured_body = body

    if not structured_body:
        # 뉴스1은 공개 기사 문단을 페이지 데이터의 텍스트 블록으로 제공합니다.
        page_data = soup.select_one('script#__NEXT_DATA__[type="application/json"]')

        if page_data:
            try:
                blocks = json.loads(page_data.string or "")["props"]["pageProps"]["articleView"]["contentArrange"]
            except (ValueError, TypeError, KeyError, RecursionError):
                blocks = []

            if isinstance(blocks, list):
                structured_body = "\n".join(
                    block["content"].strip()
                    for block in blocks
                    if isinstance(block, dict)
                    and block.get("type") == "text"
                    and isinstance(block.get("content"), str)
                    and block["content"].strip()
                )

    for tag in soup.select(
        "script, style, nav, aside, footer, figure, header, "
        ".related, .related-news, .related_news, .article-related, #article_main .newLoginBox"
    ):
        tag.decompose()

    if structured_body:
        return published, structured_body[:24000]

    for selector in BODY_SELECTORS:
        for node in soup.select(selector):
            # 언론사에 따라 기사 문장이 문단이나 별도 태그가 없는 텍스트로 들어갑니다.
            parts = []

            for child in node.descendants:
                if isinstance(child, Tag) and child.name in BLOCK_TAGS:
                    parts.append("\n")
                elif isinstance(child, NavigableString) and not isinstance(child, Comment) and child.strip():
                    parts.append(str(child).strip())

            body = " ".join(parts)

            if len(body.strip()) >= 40:
                return published, body[:24000]

    return published, ""


def read_article(url):
    deadline = monotonic() + 12
    try:
        for _ in range(4):
            target = urlsplit(url)
            if (target.scheme not in {"http", "https"} or not target.hostname
                    or target.username or target.password or target.port not in {None, 80, 443}):
                return None
            remaining = deadline - monotonic()
            if remaining <= 0:
                return None
            connection = PublicHTTPSConnection(target.hostname, timeout=min(remaining, 5))
            try:
                path = target.path or "/"
                if target.query:
                    path += "?" + target.query
                connection.request("GET", path, headers={"User-Agent": "Sirens/1.0", "Accept": "text/html"})
                with connection.getresponse() as response:
                    if response.status in {301, 302, 303, 307, 308} and response.getheader("Location"):
                        url = urljoin(url, response.getheader("Location"))
                        continue
                    if response.status != 200 or response.headers.get_content_type() not in {
                        "text/html", "application/xhtml+xml",
                    }:
                        return None
                    raw = bytearray()
                    while len(raw) <= MAX_BYTES and monotonic() < deadline:
                        chunk = response.read1(65536)
                        if not chunk:
                            return parse_article(bytes(raw))
                        raw.extend(chunk)
                    return None
            finally:
                connection.close()
    except (OSError, ValueError, HTTPException):
        return None
    return None
