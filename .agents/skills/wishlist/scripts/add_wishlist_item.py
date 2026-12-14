#!/usr/bin/env python3
"""Deterministic helper for adding, listing, and checking off items in docs/WISHLIST.md."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

SECTION_HEADINGS: dict[str, str] = {
    "bugs": "## Rough Edges & Bugs",
    "questions": "## Questions",
    "ux": "## UX & Workflow Tweaks",
    "features": "## Feature Wishlist & Exploratory R&D",
    "notes": "## Notes & Ideas Scratchpad",
}

DEFAULT_WISHLIST_PATH = Path(__file__).resolve().parents[4] / "docs" / "WISHLIST.md"


def _strip_bullet_prefix(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^-\s*\[[ xX]\]\s*", "", cleaned)
    cleaned = re.sub(r"^[-*]\s+", "", cleaned)
    return cleaned.strip()


def _normalize_for_dedup(text: str) -> str:
    cleaned = _strip_bullet_prefix(text).lower()
    return re.sub(r"[^a-z0-9]+", " ", cleaned).strip()


def _is_placeholder(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped in {"-", "- [ ]"}
        or stripped.startswith("- [ ] *(Add new")
        or stripped.startswith("*(Completed")
        or stripped.startswith("*Completed")
    )


def _find_section_bounds(lines: list[str], heading: str) -> tuple[int, int]:
    start_idx = -1
    for i, line in enumerate(lines):
        if line.strip() == heading:
            start_idx = i
            break
    if start_idx < 0:
        raise ValueError(f"Section heading not found: {heading!r}")

    end_idx = len(lines)
    for i in range(start_idx + 1, len(lines)):
        stripped = lines[i].strip()
        if stripped == "---" or stripped.startswith("## "):
            end_idx = i
            break
    return (start_idx, end_idx)


def add_items(
    path: Path,
    section_key: str,
    texts: list[str],
    *,
    force: bool = False,
) -> list[str]:
    """Append formatted items into `section_key`; return concise status lines."""
    heading = SECTION_HEADINGS[section_key]
    raw = path.read_text(encoding="utf-8")
    had_trailing_nl = raw.endswith("\n")
    lines = raw.splitlines()

    existing_norms = {
        _normalize_for_dedup(line)
        for line in lines
        if line.lstrip().startswith(("- [ ]", "- [x]", "- ")) and not _is_placeholder(line)
    }

    messages: list[str] = []
    changed = False
    for raw_text in texts:
        body = _strip_bullet_prefix(raw_text)
        if not body:
            continue
        norm = _normalize_for_dedup(body)
        if not force and norm and norm in existing_norms:
            messages.append(f"Skipped duplicate: {body}")
            continue

        start_idx, end_idx = _find_section_bounds(lines, heading)
        formatted = f"- {body}" if section_key == "notes" else f"- [ ] {body}"

        # Replace lone blank "- " placeholder inside Notes section on first real note
        replaced = False
        if section_key == "notes":
            for idx in range(start_idx + 1, end_idx):
                if lines[idx].strip() == "-":
                    lines[idx] = formatted
                    replaced = True
                    break

        if not replaced:
            # Find last non-blank line before section end (e.g. before "---")
            insert_idx = start_idx + 1
            for idx in range(start_idx + 1, end_idx):
                if lines[idx].strip():
                    insert_idx = idx + 1
            lines.insert(insert_idx, formatted)

        existing_norms.add(norm)
        changed = True
        messages.append(f"[{heading.removeprefix('## ')}] Added: {formatted}")

    if changed:
        out = "\n".join(lines) + ("\n" if had_trailing_nl else "")
        path.write_text(out, encoding="utf-8")
    return messages


def list_open_items(path: Path) -> list[str]:
    """Return formatted lines of current open items grouped by section."""
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for key, heading in SECTION_HEADINGS.items():
        try:
            start_idx, end_idx = _find_section_bounds(lines, heading)
        except ValueError:
            continue
        items: list[str] = []
        for idx in range(start_idx + 1, end_idx):
            s = lines[idx].strip()
            if not s or _is_placeholder(s):
                continue
            if key == "notes":
                if s.startswith("- "):
                    items.append(f"  {s}")
            elif s.startswith("- [ ] "):
                items.append(f"  {s}")
        if items:
            out.append(f"{heading.removeprefix('## ')}:")
            out.extend(items)
    return out


def mark_done(path: Path, query: str) -> str:
    """Check off the first open `- [ ] ` item containing `query` (case-insensitive)."""
    needle = query.strip().lower()
    if not needle:
        return "Empty query; nothing marked done."
    raw = path.read_text(encoding="utf-8")
    had_trailing_nl = raw.endswith("\n")
    lines = raw.splitlines()

    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped.startswith("- [ ] ") or _is_placeholder(stripped):
            continue
        if needle in stripped.lower():
            lines[idx] = line.replace("- [ ] ", "- [x] ", 1)
            out = "\n".join(lines) + ("\n" if had_trailing_nl else "")
            path.write_text(out, encoding="utf-8")
            return f"Checked off: {lines[idx].strip()}"
    return f"No open wishlist item matched: {query!r}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage docs/WISHLIST.md entries safely.")
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_WISHLIST_PATH,
        help="Path to WISHLIST.md (defaults to docs/WISHLIST.md)",
    )
    parser.add_argument(
        "--section",
        choices=tuple(SECTION_HEADINGS.keys()),
        help="Target wishlist section",
    )
    parser.add_argument(
        "--text",
        action="append",
        default=[],
        help="Item text to add (repeatable)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Add even if a similar item already exists",
    )
    parser.add_argument("--list", action="store_true", help="List open wishlist items")
    parser.add_argument("--done", help="Mark first matching open item as [x]")

    args = parser.parse_args(argv)
    if args.list:
        for line in list_open_items(args.file):
            print(line)
        return 0
    if args.done:
        print(mark_done(args.file, args.done))
        return 0
    if not args.section or not args.text:
        parser.error("Provide --section and --text, or --list, or --done.")
    for msg in add_items(args.file, args.section, args.text, force=args.force):
        print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
