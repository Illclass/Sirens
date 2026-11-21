from itertools import groupby, pairwise


def extract_tables(page, *, recover_geometry=False) -> list:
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

    if recover_geometry:
        for grid in ruled_grids(page):
            bounds = (grid[0][0][0], grid[0][0][1], grid[-1][-1][2], grid[-1][-1][3])
            if any(overlapping_grid(bounds, table["bbox"]) for table in tables):
                continue
            table_id = f"p{page.number + 1}_t{len(tables)}"
            rows = [
                {"row_index": i, "cells": [
                    {"column_index": j, "bbox": list(box),
                     "text": page.get_text("text", clip=box, sort=True).strip()}
                    for j, box in enumerate(row)
                ]}
                for i, row in enumerate(grid)
            ]
            if sum(sum(bool(cell["text"]) for cell in row["cells"]) >= 2 for row in rows) < 2:
                continue
            tables.append({
                "table_id": table_id, "page_number": page.number + 1, "type": "table",
                "status": "unverified", "bbox": list(bounds),
                "row_count": len(grid), "col_count": len(grid[0]),
                "header": {"names": [cell["text"] for cell in rows[0]["cells"]],
                           "external": False, "bbox": [*bounds[:3], grid[0][0][3]]},
                "rows": rows,
            })

        for table in tables:
            link_merged_cells(table)

    return tables


def overlapping_grid(first, second):
    width = max(0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0, min(first[3], second[3]) - max(first[1], second[1]))
    return width * height > 0.5 * (first[2] - first[0]) * (first[3] - first[1])


def ruled_grids(page):
    """Recover full rectangular grids from stroked rules when the detector misses them."""
    horizontal = set()
    vertical = set()
    for drawing in page.get_drawings():
        if drawing["type"] != "s":
            continue
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            a, b = item[1:]
            if abs(a.y - b.y) < 0.1 and abs(a.x - b.x) >= 12:
                left, right = sorted((round(a.x, 1), round(b.x, 1)))
                horizontal.add((left, right, round(a.y, 1)))
            elif abs(a.x - b.x) < 0.1 and abs(a.y - b.y) >= 12:
                top, bottom = sorted((round(a.y, 1), round(b.y, 1)))
                vertical.add((round(a.x, 1), top, bottom))

    tolerance = 2
    for (left, right), rules in groupby(sorted(horizontal), key=lambda line: line[:2]):
        levels = [y for _, _, y in rules]
        bands = []
        for top, bottom in pairwise(levels):
            edges = tuple(sorted({x for x, y0, y1 in vertical
                                  if left - tolerance <= x <= right + tolerance
                                  and y0 <= top + tolerance and y1 >= bottom - tolerance}))
            if (bottom - top < 8 or len(edges) < 3
                    or abs(edges[0] - left) > tolerance or abs(edges[-1] - right) > tolerance
                    or any(x1 - x0 < 8 for x0, x1 in pairwise(edges))):
                edges = ()
            bands.append((edges, top, bottom))

        for edges, run in groupby(bands, key=lambda band: band[0]):
            rows = list(run)
            if edges and len(rows) >= 2:
                yield [[(x0, top, x1, bottom) for x0, x1 in pairwise(edges)]
                       for _, top, bottom in rows]


def link_merged_cells(table):
    """Connect covered slots to the cell whose detected rectangle spans them."""
    rows = table["rows"]
    anchors = [cell for row in rows for cell in row["cells"] if cell["bbox"]]
    if not anchors:
        return
    # The detector indexes columns by distinct left coordinates and rows by top coordinates.
    column_starts = sorted({cell["bbox"][0] for cell in anchors})
    row_starts = [min(cell["bbox"][1] for cell in row["cells"] if cell["bbox"]) for row in rows]
    if len(column_starts) != table["col_count"] or row_starts != sorted(set(row_starts)):
        return

    for row_index, row in enumerate(rows):
        for col_index, cell in enumerate(row["cells"]):
            cell["cell_id"] = f"{table['table_id']}_r{row_index}_c{col_index}"
    for row_index, row in enumerate(rows):
        for col_index, cell in enumerate(row["cells"]):
            if not cell["bbox"]:
                continue
            _, _, right, bottom = cell["bbox"]
            row_end = row_index + 1
            while row_end < len(rows) and row_starts[row_end] < bottom - 0.25:
                row_end += 1
            col_end = col_index + 1
            while col_end < len(column_starts) and column_starts[col_end] < right - 0.25:
                col_end += 1
            covered = [slot for covered_row in rows[row_index:row_end]
                       for slot in covered_row["cells"][col_index:col_end] if slot is not cell]
            if any(slot["bbox"] or slot.get("covered_by") for slot in covered):
                continue
            cell.update(row_span=row_end - row_index, col_span=col_end - col_index)
            for slot in covered:
                slot["covered_by"] = cell["cell_id"]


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
