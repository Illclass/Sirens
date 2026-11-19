
def extract_tables(page) -> list:
    detected = page.find_tables(
        add_lines=join_table_lines(page),
        snap_x_tolerance=1.5,
    )
    tables = []

    for table_index, table in enumerate(detected.tables):
        rows = []

        for row_index, row in enumerate(table.rows):
            cells = []

            for col_index, bbox in enumerate(row.cells):
                text = None

                if bbox is not None:
                    text = page.get_text(
                        "text", clip=bbox, sort=True,
                    ).strip()

                cells.append({
                    "column_index": col_index,
                    "text": text,
                    "bbox": list(bbox) if bbox else None,
                })

            rows.append({
                "row_index": row_index,
                "cells": cells,
            })

        header = table.header

        tables.append({
            "table_id": f"p{page.number + 1}_t{table_index}",
            "page_number": page.number + 1,
            "type": "table",
            "status": "unverified",
            "bbox": list(table.bbox),
            "row_count": table.row_count,
            "col_count": table.col_count,
            "header": {
                "names": list(header.names),
                "external": header.external,
                "bbox": list(header.bbox) if header.bbox else None,
            },
            "rows": rows,
        })

    return tables


def join_table_lines(page) -> list:
    """짧은 조각으로 나뉜 표의 가로·세로 점선을 연결"""

    segments = {}

    for drawing in page.get_drawings():
        if drawing["type"] not in ("s", "fs"):
            continue

        for item in drawing["items"]:
            if item[0] != "l":
                continue

            start, end = item[1:]

            if (
                abs(start.x - end.x) <= 0.1
                and 0 < abs(start.y - end.y) < 1
            ):
                key = ("v", round((start.x + end.x) / 2, 2))
                span = sorted((start.y, end.y))
            elif (
                abs(start.y - end.y) <= 0.1
                and 0 < abs(start.x - end.x) < 1
            ):
                key = ("h", round((start.y + end.y) / 2, 2))
                span = sorted((start.x, end.x))
            else:
                continue

            segments.setdefault(key, []).append(span)

    joined = []

    for (direction, position), spans in segments.items():
        spans.sort()
        start, end = spans[0]

        for y0, y1 in spans[1:]:
            if y0 - end <= 3:
                end = max(end, y1)
                continue

            if end - start >= 3:
                joined.append((direction, position, start, end))

            start, end = y0, y1

        if end - start >= 3:
            joined.append((direction, position, start, end))

    return [
        ((position, start), (position, end))
        if direction == "v"
        else ((start, position), (end, position))
        for direction, position, start, end in joined
    ]
