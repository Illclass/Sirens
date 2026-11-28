"""리포트 HTML의 A4 인쇄 쪽수를 추정합니다.

서버에는 브라우저 인쇄 엔진이 없으므로, 인쇄 CSS(report.css의 @media print)의 글자 크기·줄 간격·열 너비로
블록마다 줄 수를 세어 높이를 더합니다. 계수는 크롬 PDF 인쇄의 실제 쪽수에 맞춰 보정했습니다.
리포트 분량을 정할 때만 쓰며, 정확한 쪽 나눔을 재현하지는 않습니다.
"""
import math
from html.parser import HTMLParser


PAGE_HEIGHT = 1005         # A4 297mm에서 위아래 여백 31mm를 뺀 높이(96dpi px)
FULL_WIDTH = 680           # 좌우 여백 15mm를 뺀 본문 폭
ENTRY_WIDTH = 680 - 132    # 항목 두 열 중 본문 열(구분 열 118px + 간격 14px 제외)
# (글자 크기 px, 줄 높이 px, 블록 뒤 간격 px)
STYLES = {
    "entry": (12.0, 19.2, 15), "entry_li": (12.0, 19.2, 14), "entry_line": (12.0, 19.2, 12), "h1": (26.7, 40, 30), "h2": (16.7, 26, 30),
    "h3": (14.0, 22.4, 8), "date": (12.0, 19.2, 8), "body": (13.3, 21.3, 11), "row": (11.3, 18, 8),
    "group": (13.5, 21.6, 30),
}
ITEM_GAP = 48              # 항목 사이 구분선과 위아래 간격
# 크롬 PDF 인쇄로 보정: 실제 = 1.021 × 추정 − 0.165. 분야 리포트 28건(1~5쪽, 목록·줄 간격 넓힌 뒤)에서
# 최대 오차 0.31쪽, RMSE 0.10쪽. 짧은 리포트의 고정 여백과 긴 리포트의 쪽 나눔 빈칸 차이를 맞춥니다.
CALIBRATION = (1.021, -0.165)


def _text_width(text, size):
    """글자 폭 합(px). 한글·한자는 글자 크기, 공백은 0.3배, 그 밖의 문자는 0.55배로 셉니다."""

    width = 0.0

    for char in text:
        if char.isspace():
            width += 0.3
        elif ord(char) >= 0x1100:
            width += 1.0
        else:
            width += 0.55

    return width * size


class _Layout(HTMLParser):
    BLOCKS = {"h1", "h2", "h3", "p", "li", "dd", "dt", "tr"}

    def __init__(self):
        super().__init__()
        self.stack = []
        self.height = 0.0
        self.entry_depth = 0
        self.items = 0

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()

        if tag == "dl" and "report-entry-data" in classes:
            self.entry_depth += 1

        if tag in ("article", "div") and "report-item" in classes:
            self.items += 1

        if tag in self.BLOCKS:
            self.stack.append([tag, classes, []])

    def handle_endtag(self, tag):
        if tag == "dl" and self.entry_depth:
            self.entry_depth -= 1

        if tag not in self.BLOCKS or not self.stack or self.stack[-1][0] != tag:
            return

        name, classes, parts = self.stack.pop()
        text = " ".join("".join(parts).split())

        if name == "dt" and "report-group" not in classes:
            return  # 구분 열은 같은 행의 본문 열 높이에 포함됩니다.

        if not text and name in ("dd", "li") and self.entry_depth:
            # 목록·줄로만 채운 행과 목록 항목도 간격은 차지합니다(글 높이는 안쪽 li·p에서 셉니다).
            self.height += STYLES["entry" if name == "dd" else "entry_li"][2]
            return

        if not text and name != "tr":
            return

        if name == "dt":
            style, width = STYLES["group"], FULL_WIDTH
        elif self.entry_depth and name in ("dd", "li", "p"):
            # 항목 안의 줄(p)은 본문 열 폭을 씁니다. 표지가 붙은 줄은 표지가 내용 위 한 줄(약 20px)을 더 차지합니다.
            width = ENTRY_WIDTH
            style = STYLES["entry_li" if name == "li" else "entry_line" if name == "p" else "entry"]

            if "report-line-sub" in classes:
                self.height += 20
        elif name in ("h1", "h2", "h3"):
            style, width = STYLES[name], FULL_WIDTH
        elif name == "p" and "report-date" in classes:
            style, width = STYLES["date"], FULL_WIDTH
        elif name == "tr":
            style, width = STYLES["row"], FULL_WIDTH - 200
        else:
            style, width = STYLES["body"], FULL_WIDTH - 30

        size, line, gap = style
        lines = max(1, math.ceil(_text_width(text, size) / width))
        self.height += lines * line + gap

    def handle_data(self, data):
        if self.stack:
            self.stack[-1][2].append(data)


def estimate_pages(markup):
    """리포트 HTML의 A4 인쇄 쪽수 추정값(소수)을 돌려줍니다."""

    layout = _Layout()
    layout.feed(markup)
    layout.close()
    raw = (layout.height + max(0, layout.items - 1) * ITEM_GAP) / PAGE_HEIGHT
    slope, intercept = CALIBRATION
    return max(0.0, slope * raw + intercept)
