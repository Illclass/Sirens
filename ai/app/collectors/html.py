"""HTML 본문의 문단과 줄바꿈을 평문으로 보존합니다."""

import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag


BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "dd", "details", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "li", "main", "ol", "p", "pre", "section", "summary", "table", "tr", "ul",
}
SKIPPED_TAGS = {"script", "style", "template", "noscript"}


def body_text(element):
    """블록 태그와 br에서 줄을 나누고 인라인 텍스트는 이어 읽습니다."""

    if element is None:
        return ""

    parts = []
    nodes = [(element, False)]

    def boundary():
        if parts and parts[-1] == " ":
            parts.pop()

        if parts and parts[-1] != "\n":
            parts.append("\n")

    while nodes:
        node, closing = nodes.pop()

        if isinstance(node, Comment):
            continue

        if isinstance(node, NavigableString):
            text = node if node.parent and node.parent.name == "pre" else re.sub(r"\s+", " ", node)

            if text != " " or (parts and parts[-1] != "\n"):
                parts.append(text)

            continue

        if not isinstance(node, Tag) or node.name in SKIPPED_TAGS:
            continue

        if node.name == "br":
            parts.append("\n")
            continue

        if node.name in BLOCK_TAGS:
            boundary()

        if closing:
            if node.name in {"td", "th"}:
                parts.append(" ")

            continue

        nodes.append((node, True))
        nodes.extend((child, False) for child in reversed(node.contents))

    return "\n".join(line.strip() for line in "".join(parts).splitlines()).strip()


def body_from_snapshot(path, selector, saved, *, legacy_separator):
    """기존 수집본과 같은 HTML이면 보관된 원본에서 문단을 다시 읽습니다."""

    if not path.is_file():
        return saved

    if path.resolve() != path.absolute():
        raise ValueError("본문 원본 경로에 심볼릭 링크 또는 상대 경로 요소가 있습니다.")

    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    content = soup.select_one(selector)

    if content is None or content.get_text(legacy_separator, strip=True) != (saved or ""):
        return saved

    return body_text(content)
