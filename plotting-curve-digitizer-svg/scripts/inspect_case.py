#!/usr/bin/env python3
"""
inspect_case.py — Harbor case & meta.json inspector for plotting-curve-digitizer-svg (S05).
Discovers image files, meta.json, /input/case.json, task.md, and output_contract.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


def inspect_case(input_dir: Path) -> Dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    images: List[str] = []
    metas: List[str] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            images.append(str(p))
        elif p.suffix.lower() == ".json" and p.name != "case.json":
            metas.append(str(p))

    return {
        "case_id": case_data.get("case_id") or "",
        "images": images,
        "meta_files": metas,
        "output_contract": case_data.get("output_contract") or {},
        "task_md_excerpt": task_md[:2500],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect S05 curve-digitizer inputs.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="/app/work/s05_brief.json")
    args = parser.parse_args()

    brief = inspect_case(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
