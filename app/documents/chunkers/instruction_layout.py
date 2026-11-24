"""훈령·예규·고시 위임전결표의 열 제목과 출처."""
import re

def delegation_table_header(table):
    rows = table["rows"][:2]

    if len(rows) != 2 or not any(
        re.sub(r"\s+", "", cell.get("text") or "") == "위임전결권자"
        and cell.get("col_span", 1) > 1 for cell in rows[0]["cells"]
    ):
        return None

    labels, cell_ids = [], []

    for row in rows:
        for cell in row["cells"]:
            text = " ".join((cell.get("text") or "").split())

            if not text or cell.get("covered_by"):
                continue

            first = cell["column_index"] + 1
            last = first + cell.get("col_span", 1) - 1
            column = f"{first}~{last}" if first != last else str(first)
            labels.append(f"열 {column}: {text}")
            cell_ids.append(cell["cell_id"])

    return " | ".join(labels), cell_ids
