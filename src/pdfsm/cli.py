"""Command-line interface: ``pdfsm merge|split|info|gui``."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Tuple

from pypdf.errors import PdfReadError

from . import core

EPILOG = """\
page specs (1-based, inclusive): 1-3,5,8-  |  -4  |  end  |  9-1 (reversed)

examples:
  pdfsm merge -o out.pdf a.pdf b.pdf:1-3 c.pdf:5-
  pdfsm split book.pdf --each
  pdfsm split book.pdf --every 10 -d chapters/
  pdfsm split book.pdf --ranges 1-3 4-10 11-
  pdfsm gui
"""


def _input_with_spec(arg: str) -> Tuple[str, Optional[str]]:
    """``file.pdf:1-3`` -> (``file.pdf``, ``1-3``). An existing path wins."""
    if os.path.exists(arg) or ":" not in arg:
        return arg, None
    path, _, spec = arg.rpartition(":")
    return path, spec


def _cmd_merge(args: argparse.Namespace) -> int:
    items = []
    for arg in args.inputs:
        path, spec = _input_with_spec(arg)
        if not os.path.isfile(path):
            raise core.SpecError(f"no such file: {path}")
        items.append(core.MergeItem(path, spec))
    if os.path.exists(args.output) and not args.force:
        raise core.SpecError(f"{args.output} exists (use --force to overwrite)")
    data = core.merge(items)
    with open(args.output, "wb") as f:
        f.write(data)
    print(f"wrote {args.output} ({core.page_count(data)} pages)")
    return 0


def _cmd_split(args: argparse.Namespace) -> int:
    if args.every is not None:
        mode = "every"
    elif args.ranges:
        mode = "ranges"
    else:
        mode = "each"
    stem = args.prefix or os.path.splitext(os.path.basename(args.input))[0]
    parts = core.split(args.input, mode=mode, every=args.every, ranges=args.ranges, stem=stem)
    outdir = args.dir or "."
    os.makedirs(outdir, exist_ok=True)
    targets = [os.path.join(outdir, name) for name, _ in parts]
    clashes = [t for t in targets if os.path.exists(t)]
    if clashes and not args.force:
        raise core.SpecError(f"{clashes[0]} exists (use --force to overwrite)")
    for target, (_, data) in zip(targets, parts):
        with open(target, "wb") as f:
            f.write(data)
        print(f"wrote {target}")
    return 0


def _cmd_info(args: argparse.Namespace) -> int:
    for path in args.inputs:
        print(f"{path}: {core.page_count(path)} pages")
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    from .web import serve

    serve(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pdfsm",
        description="Merge and split PDF files.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="command", required=True)

    m = sub.add_parser("merge", help="combine PDFs (or parts of them) into one")
    m.add_argument("inputs", nargs="+", metavar="FILE[:PAGES]")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("-f", "--force", action="store_true", help="overwrite output")
    m.set_defaults(func=_cmd_merge)

    s = sub.add_parser("split", help="split one PDF into several")
    s.add_argument("input")
    how = s.add_mutually_exclusive_group()
    how.add_argument("--each", action="store_true", help="one file per page (default)")
    how.add_argument("--every", type=int, metavar="N", help="chunks of N pages")
    how.add_argument("--ranges", nargs="+", metavar="PAGES", help="one file per page spec")
    s.add_argument("-d", "--dir", help="output directory (default: current)")
    s.add_argument("-p", "--prefix", help="output file name prefix (default: input name)")
    s.add_argument("-f", "--force", action="store_true", help="overwrite outputs")
    s.set_defaults(func=_cmd_split)

    i = sub.add_parser("info", help="show page counts")
    i.add_argument("inputs", nargs="+")
    i.set_defaults(func=_cmd_info)

    g = sub.add_parser("gui", help="open the simple browser interface")
    g.add_argument("--host", default="127.0.0.1")
    g.add_argument("--port", type=int, default=8765, help="0 = pick a free port")
    g.add_argument("--no-browser", action="store_true", help="don't open a browser")
    g.set_defaults(func=_cmd_gui)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (core.SpecError, PdfReadError, OSError) as e:
        print(f"pdfsm: error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
