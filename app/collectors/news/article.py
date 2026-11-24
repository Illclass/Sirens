"""언론사 공개 원문에서 본문과 발행일을 메모리로 읽습니다."""
import ipaddress
import socket
from datetime import date
from http.client import HTTPException, HTTPSConnection
from time import monotonic
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


MAX_BYTES = 2_500_000
BODY_SELECTORS = (
    "#article-view-content-div", "[itemprop=articleBody]", "#articleBody",
    "#articleBodyContents", "#dic_area", "#article_body", "#textinput", ".article-body",
    ".article_body", ".articlebody", ".article-text", ".article_view",
    ".article_txt", ".news_article", "#news_body_area", "#news_body",
    "#CmAdContent", ".article-content", ".article_content", ".story-news",
    "article",
)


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

    for tag in soup.select("script, style, nav, aside, footer, figure, header, "
                           ".related, .related-news, .related_news, .article-related"):
        tag.decompose()
    for selector in BODY_SELECTORS:
        for node in soup.select(selector):
            # 문단 내부의 강조 태그는 문장을 끊지 않습니다.
            paragraphs = [p.get_text(" ", strip=True) for p in node.select("p, li")]
            body = "\n".join(paragraphs) if any(paragraphs) else node.get_text("\n", strip=True)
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
