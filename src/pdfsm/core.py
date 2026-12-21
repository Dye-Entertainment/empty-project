"""PDF merge/split logic, independent of any user interface.

Page specs are 1-based and inclusive, e.g. ``"1-3,5,8-"``:

* ``N``       a single page
* ``N-M``     pages N..M (if N > M the pages are taken in reverse order)
* ``N-``      page N to the last page
* ``-M``      first page to page M
* ``end``     may be used in place of a number for the last page
* empty / ``all`` means every page
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from typing import BinaryIO, Iterable, List, Sequence, Tuple, Union

from pypdf import PdfReader, PdfWriter

Source = Union[str, "os.PathLike[str]", bytes, BinaryIO]


class SpecError(ValueError):
    """Raised for an invalid page spec or split option."""


def _page_number(token: str, page_count: int) -> int:
    token = token.strip().lower()
    if token in ("end", "last"):
        return page_count
    try:
        n = int(token)
    except ValueError:
        raise SpecError(f"not a page number: {token!r}") from None
    if n < 1 or n > page_count:
        raise SpecError(f"page {n} is out of range (document has {page_count} pages)")
    return n


def parse_pages(spec: str | None, page_count: int) -> List[int]:
    """Turn a page spec into a list of 0-based page indexes, in order."""
    if page_count < 1:
        raise SpecError("document has no pages")
    spec = (spec or "").strip()
    if spec == "" or spec.lower() == "all":
        return list(range(page_count))
    pages: List[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            raise SpecError(f"empty item in page spec {spec!r}")
        if "-" in part:
            start_s, _, end_s = part.partition("-")
            start = _page_number(start_s, page_count) if start_s.strip() else 1
            end = _page_number(end_s, page_count) if end_s.strip() else page_count
            step = 1 if end >= start else -1
            pages.extend(i - 1 for i in range(start, end + step, step))
        else:
            pages.append(_page_number(part, page_count) - 1)
    return pages


def _reader(source: Source) -> PdfReader:
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    return PdfReader(source)


def _write(writer: PdfWriter) -> bytes:
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def page_count(source: Source) -> int:
    return len(_reader(source).pages)


@dataclass
class MergeItem:
    source: Source
    pages: str | None = None  # page spec; None = all pages


def merge(items: Sequence[MergeItem]) -> bytes:
    """Concatenate the selected pages of each item, in the given order."""
    if not items:
        raise SpecError("nothing to merge")
    writer = PdfWriter()
    for item in items:
        reader = _reader(item.source)
        for idx in parse_pages(item.pages, len(reader.pages)):
            writer.add_page(reader.pages[idx])
    return _write(writer)


def split_groups(
    count: int,
    *,
    mode: str,
    every: int | None = None,
    ranges: Iterable[str] | None = None,
) -> List[List[int]]:
    """Work out which 0-based pages go into each output file.

    mode: ``"each"`` (one file per page), ``"every"`` (chunks of *every* pages)
    or ``"ranges"`` (one output per page spec in *ranges*).
    """
    if mode == "each":
        return [[i] for i in range(count)]
    if mode == "every":
        if not every or every < 1:
            raise SpecError("'every' must be a positive number of pages")
        return [list(range(i, min(i + every, count))) for i in range(0, count, every)]
    if mode == "ranges":
        specs = [r for r in (ranges or []) if r.strip()]
        if not specs:
            raise SpecError("give at least one page range")
        return [parse_pages(r, count) for r in specs]
    raise SpecError(f"unknown split mode {mode!r}")


def _label(pages: Sequence[int]) -> str:
    first, last = pages[0] + 1, pages[-1] + 1
    contiguous = list(pages) == list(range(pages[0], pages[-1] + 1))
    if len(pages) == 1:
        return f"p{first}"
    if contiguous:
        return f"p{first}-{last}"
    return f"p{first}-etc"


def split(
    source: Source,
    *,
    mode: str = "each",
    every: int | None = None,
    ranges: Iterable[str] | None = None,
    stem: str = "part",
) -> List[Tuple[str, bytes]]:
    """Split one PDF into several. Returns ``[(filename, pdf_bytes), ...]``."""
    reader = _reader(source)
    groups = split_groups(len(reader.pages), mode=mode, every=every, ranges=ranges)
    width = len(str(len(groups)))
    out: List[Tuple[str, bytes]] = []
    for n, group in enumerate(groups, 1):
        writer = PdfWriter()
        for idx in group:
            writer.add_page(reader.pages[idx])
        out.append((f"{stem}_{n:0{width}d}_{_label(group)}.pdf", _write(writer)))
    return out
