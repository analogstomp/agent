"""Convert report HTML into Wix Ricos Rich Content AST nodes.

Big-picture role:
    Pure HTML-to-Ricos converter extracted from `nhl_betting.wix_cms` so Rich Content
    serialization and theme styling stay decoupled from Wix Media/Data REST API logic.

Dependencies:
    - External: `beautifulsoup4`.
    - Callers: `nhl_betting.wix_cms`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag


@dataclass(frozen=True, slots=True)
class RicosTheme:
    """Visual defaults applied when generating Wix Ricos Rich Content nodes."""

    table_header_bg: str = "#116DFF"
    table_header_fg: str = "#FFFFFF"
    table_min_col_width: int = 120
    table_row_height: int = 47


DEFAULT_RICOS_THEME = RicosTheme()


def _ricos_text(text: str, decorations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "type": "TEXT",
        "textData": {"text": text, "decorations": decorations or []},
    }


def _inline_rich_content(
    element: Tag,
    *,
    table_header: bool = False,
    theme: RicosTheme = DEFAULT_RICOS_THEME,
) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for text_node in element.descendants:
        if not isinstance(text_node, NavigableString):
            continue
        text = re.sub(r"\s+", " ", str(text_node))
        if not text:
            continue

        ancestors: list[Tag] = []
        ancestor = text_node.parent
        while isinstance(ancestor, Tag) and ancestor is not element:
            ancestors.append(ancestor)
            ancestor = ancestor.parent
        tag_names = {tag.name for tag in ancestors}
        decorations: list[dict[str, Any]] = []
        if table_header or tag_names.intersection({"b", "strong"}):
            decorations.append({"type": "BOLD", "fontWeightValue": 700})
        if "i" in tag_names or "em" in tag_names:
            decorations.append({"type": "ITALIC", "italicData": True})
        if table_header:
            decorations.append(
                {"type": "COLOR", "colorData": {"foreground": theme.table_header_fg}}
            )
        link = next((tag for tag in ancestors if tag.name == "a"), None)
        if link:
            href = link.get("href", "")
            parsed_url = urlsplit(href)
            if parsed_url.scheme in {"http", "https"} and parsed_url.netloc:
                decorations.append(
                    {
                        "type": "LINK",
                        "linkData": {
                            "link": {"url": href, "target": "BLANK"},
                        },
                    }
                )
        if nodes and nodes[-1]["textData"]["decorations"] == decorations:
            nodes[-1]["textData"]["text"] += text
        else:
            nodes.append(_ricos_text(text, decorations))
    return nodes


def _ricos_paragraph(
    element: Tag,
    *,
    table_header: bool = False,
    theme: RicosTheme = DEFAULT_RICOS_THEME,
) -> dict[str, Any]:
    return {
        "type": "PARAGRAPH",
        "nodes": _inline_rich_content(element, table_header=table_header, theme=theme),
        "paragraphData": {"textStyle": {"textAlignment": "AUTO"}},
    }


def _ricos_table(
    table: Tag,
    *,
    theme: RicosTheme = DEFAULT_RICOS_THEME,
) -> dict[str, Any] | None:
    html_rows = table.find_all("tr")
    if not html_rows:
        return None

    column_count = max(
        (len(row.find_all(["th", "td"], recursive=False)) for row in html_rows),
        default=0,
    )
    if not column_count:
        return None

    rows: list[dict[str, Any]] = []
    for row_index, html_row in enumerate(html_rows):
        html_cells = html_row.find_all(["th", "td"], recursive=False)
        is_header = row_index == 0 and bool(html_row.find_parent("thead"))
        cells: list[dict[str, Any]] = []
        for column_index in range(column_count):
            cell = html_cells[column_index] if column_index < len(html_cells) else None
            is_header_cell = is_header or (cell is not None and cell.name == "th")
            cell_data: dict[str, Any] = {
                "cellStyle": {"verticalAlignment": "MIDDLE"},
                "borderColors": {},
            }
            if is_header_cell:
                cell_data["cellStyle"]["backgroundColor"] = theme.table_header_bg
            paragraph = (
                _ricos_paragraph(cell, table_header=is_header_cell, theme=theme)
                if cell is not None
                else {"type": "PARAGRAPH", "nodes": [], "paragraphData": {}}
            )
            cells.append(
                {
                    "type": "TABLE_CELL",
                    "tableCellData": cell_data,
                    "nodes": [paragraph],
                }
            )
        rows.append({"type": "TABLE_ROW", "nodes": cells})

    width = 100 // column_count
    widths = [width] * column_count
    widths[-1] += 100 - sum(widths)
    return {
        "type": "TABLE",
        "nodes": rows,
        "tableData": {
            "dimensions": {
                "colsWidthRatio": widths,
                "colsMinWidth": [theme.table_min_col_width] * column_count,
                "rowsHeight": [theme.table_row_height] * len(rows),
            }
        },
    }


def _ricos_block(
    element: Tag,
    *,
    theme: RicosTheme = DEFAULT_RICOS_THEME,
) -> list[dict[str, Any]]:
    name = element.name.lower()
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return [
            {
                "type": "HEADING",
                "nodes": _inline_rich_content(element, theme=theme),
                "headingData": {
                    "level": int(name[1]),
                    "textStyle": {"textAlignment": "AUTO"},
                },
            }
        ]
    if name == "p":
        return [_ricos_paragraph(element, theme=theme)]
    if name in {"ul", "ol"}:
        list_items = [
            {"type": "LIST_ITEM", "nodes": [_ricos_paragraph(item, theme=theme)]}
            for item in element.find_all("li", recursive=False)
        ]
        list_type = "ORDERED_LIST" if name == "ol" else "BULLETED_LIST"
        list_data_key = "orderedListData" if name == "ol" else "bulletedListData"
        return [
            {
                "type": list_type,
                "nodes": list_items,
                list_data_key: {"indentation": 0},
            }
        ]
    if name == "blockquote":
        paragraphs = [
            _ricos_paragraph(child, theme=theme) for child in element.find_all("p", recursive=False)
        ]
        if not paragraphs:
            paragraphs = [_ricos_paragraph(element, theme=theme)]
        return [
            {
                "type": "BLOCKQUOTE",
                "nodes": paragraphs,
                "blockquoteData": {"indentation": 1},
            }
        ]
    if name == "hr":
        return [
            {
                "type": "DIVIDER",
                "dividerData": {
                    "lineStyle": "SINGLE",
                    "width": "LARGE",
                    "alignment": "CENTER",
                },
            }
        ]
    if name == "pre":
        code = element.get_text()
        return [
            {
                "type": "CODE_BLOCK",
                "nodes": [_ricos_text(code)] if code else [],
                "codeBlockData": {"textStyle": {"textAlignment": "AUTO"}},
            }
        ]
    if name == "table":
        table = _ricos_table(element, theme=theme)
        return [table] if table else []

    blocks: list[dict[str, Any]] = []
    for child in element.children:
        if isinstance(child, Tag):
            blocks.extend(_ricos_block(child, theme=theme))
    return blocks


def html_to_wix_rich_content(
    html_content: str,
    *,
    theme: RicosTheme = DEFAULT_RICOS_THEME,
) -> dict[str, Any]:
    """Convert report HTML into Wix Ricos nodes for a CMS Rich Content field."""
    soup = BeautifulSoup(html_content, "html.parser")
    content_root = soup.find("main") or soup.body or soup
    blocks: list[dict[str, Any]] = []
    for child in content_root.children:
        if isinstance(child, Tag):
            blocks.extend(_ricos_block(child, theme=theme))
    if not blocks:
        raise ValueError("Weekly report HTML contains no supported Rich Content blocks.")

    nodes: list[dict[str, Any]] = []
    for block in blocks:
        if nodes:
            nodes.append({"type": "PARAGRAPH"})
        nodes.append(block)
    return {"nodes": nodes}
