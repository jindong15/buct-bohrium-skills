#!/usr/bin/env python3
"""
inspect_case.py — Stdlib-only Harbor parser for plotting-g02-diagram-arrow-relayout
(challenge-1233bebf). Extracts nodes, edges, arrow corrections, target orientation,
output_contract, and safe environment/resources.yaml metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _img_dims(path: Path) -> Optional[Tuple[int, int]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            m = data[idx + 1]
            if m in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return (w, h)
            if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                idx += 2
                continue
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None


def _sanitize_resources(raw: str) -> Dict[str, Any]:
    models: List[str] = []
    tools: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        k, v = s.split(":", 1)
        if SECRET_KEY_RE.search(k):
            continue
        val = v.strip().strip("\"'")
        if not val:
            continue
        if "model" in k.lower():
            models.append(val)
        elif any(t in k.lower() for t in ("tool", "cmd", "provider", "script")):
            tools.append(f"{k.strip()}: {val}")
    return {"models": list(dict.fromkeys(models)), "tools": list(dict.fromkeys(tools))}


def _find_resources_yaml(input_dir: Path) -> Optional[Path]:
    for p in (
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        input_dir / "resources.yaml",
        Path("/environment/resources.yaml"),
    ):
        if p.is_file():
            return p
    return None


def _infer_orientation(case_data: Dict[str, Any], task_md: str) -> str:
    raw = str(
        case_data.get("target_layout")
        or case_data.get("target_orientation")
        or case_data.get("orientation")
        or case_data.get("layout")
        or ""
    ).lower()
    combined = f"{raw}\n{task_md[:1500].lower()}"
    if any(k in combined for k in ("vertical", "portrait", "top-to-bottom", "top_to_bottom", "tb", "竖版", "纵向")):
        return "vertical"
    if any(k in combined for k in ("horizontal", "landscape", "left-to-right", "left_to_right", "lr", "横版", "横向")):
        return "horizontal"
    return "unspecified"


def _normalize_nodes(case_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = case_data.get("nodes") or []
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for idx, n in enumerate(raw, 1):
            if isinstance(n, str):
                out.append({"id": n, "label": n, "group": ""})
            elif isinstance(n, dict):
                nid = str(n.get("id") or n.get("name") or n.get("label") or f"N{idx}")
                out.append(
                    {
                        "id": nid,
                        "label": str(n.get("label") or n.get("name") or nid),
                        "group": str(n.get("group") or n.get("stage") or n.get("layer") or ""),
                    }
                )
    return out


def _normalize_edges(case_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = case_data.get("edges") or case_data.get("relationships") or case_data.get("arrows") or []
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for idx, e in enumerate(raw, 1):
            if not isinstance(e, dict):
                continue
            eid = str(e.get("id") or f"E{idx:02d}")
            src = str(e.get("source") or e.get("from") or e.get("src") or "")
            dst = str(e.get("target") or e.get("to") or e.get("dst") or "")
            etype = str(e.get("type") or e.get("arrow_type") or e.get("relation") or "activation")
            out.append(
                {
                    "id": eid,
                    "source": src,
                    "target": dst,
                    "type": etype,
                    "label": str(e.get("label") or e.get("meaning") or ""),
                    "style": str(e.get("style") or ("dashed" if "feedback" in etype.lower() else "solid")),
                    "is_correction": bool(e.get("is_correction") or e.get("corrected") or e.get("fix_note")),
                    "fix_note": str(e.get("fix_note") or e.get("correction") or ""),
                }
            )
    return out


def inspect_case(input_dir: Path, case_path: Optional[Path] = None, task_path: Optional[Path] = None) -> Dict[str, Any]:
    case_file = case_path or (input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json")
    task_file = task_path or (input_dir / "task.md")
    case_data = json.loads(case_file.read_text(encoding="utf-8", errors="replace")) if case_file.is_file() else {}
    task_md = task_file.read_text(encoding="utf-8", errors="replace") if task_file.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)

    images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            images.append(
                {
                    "path": str(p),
                    "rel_path": str(p.relative_to(input_dir)),
                    "sha256": _sha256(p),
                    "dimensions": _img_dims(p),
                }
            )

    nodes = _normalize_nodes(case_data)
    edges = _normalize_edges(case_data)
    # Auto-add any endpoints referenced only in edges
    known_ids = {n["id"] for n in nodes}
    for e in edges:
        for ep in (e["source"], e["target"]):
            if ep and ep not in known_ids:
                known_ids.add(ep)
                nodes.append({"id": ep, "label": ep, "group": ""})

    return {
        "case_id": case_data.get("case_id") or "",
        "target_orientation": _infer_orientation(case_data, task_md),
        "nodes": nodes,
        "edges": edges,
        "arrow_corrections": case_data.get("corrections") or case_data.get("arrow_corrections") or [],
        "editable_scope": case_data.get("editable_scope") or case_data.get("allowed_changes") or "arrows + layout",
        "output_contract": case_data.get("output_contract") or {},
        "source_images": images,
        "resources": _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {},
        "task_md_excerpt": task_md[:3000],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G02 diagram case inputs safely.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="/app/work/case_brief.json")
    args = parser.parse_args()

    brief = inspect_case(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote G02 brief case_id={brief['case_id']!r} orient={brief['target_orientation']} "
        f"nodes={len(brief['nodes'])} edges={len(brief['edges'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
