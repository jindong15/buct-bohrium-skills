#!/usr/bin/env python3
"""
inspect_case.py — Harbor case inspector & multi-round version DAG builder for
plotting-g03-local-edit-version-guard (challenge-0000dcf9).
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


def _normalize_rounds(case_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = case_data.get("rounds") or case_data.get("edits") or case_data.get("steps") or []
    rounds: List[Dict[str, Any]] = []
    if isinstance(raw, list) and raw:
        prev_id = "v0"
        for idx, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                continue
            rid = str(item.get("round_id") or item.get("version_id") or item.get("id") or f"R{idx}")
            base = str(item.get("base_version") or item.get("base_image") or item.get("based_on") or prev_id)
            rounds.append(
                {
                    "round_id": rid,
                    "base_version": base,
                    "target_object": str(item.get("target_object") or item.get("target") or item.get("region") or ""),
                    "edit_instruction": str(item.get("edit_instruction") or item.get("modification") or item.get("instruction") or ""),
                    "protected_regions": item.get("protected_regions") or case_data.get("protected_regions") or [],
                    "replacement_assets": item.get("replacement_assets") or item.get("assets") or [],
                    "output_file": str(item.get("output_file") or ""),
                }
            )
            prev_id = rid
    else:
        # Single-round fallback from flat case_data fields
        rounds.append(
            {
                "round_id": str(case_data.get("target_version") or "R1"),
                "base_version": str(case_data.get("base_version") or case_data.get("base_image") or "v0"),
                "target_object": str(case_data.get("target_object") or case_data.get("region") or ""),
                "edit_instruction": str(case_data.get("modification") or case_data.get("edit_instruction") or ""),
                "protected_regions": case_data.get("protected_regions") or [],
                "replacement_assets": case_data.get("replacement_assets") or case_data.get("assets") or [],
                "output_file": str(case_data.get("output_file") or ""),
            }
        )
    return rounds


def _topo_order(rounds: List[Dict[str, Any]]) -> List[str]:
    by_id = {r["round_id"]: r for r in rounds}
    visited: Dict[str, int] = {}
    order: List[str] = []

    def dfs(rid: str) -> None:
        state = visited.get(rid, 0)
        if state == 2:
            return
        if state == 1:
            raise ValueError(f"Cycle detected in round dependencies involving {rid!r}")
        visited[rid] = 1
        base = by_id[rid]["base_version"]
        if base in by_id:
            dfs(base)
        visited[rid] = 2
        order.append(rid)

    for r in rounds:
        dfs(r["round_id"])
    return order


def inspect_case(input_dir: Path, case_path: Optional[Path] = None, task_path: Optional[Path] = None) -> Dict[str, Any]:
    case_file = case_path or (input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json")
    task_file = task_path or (input_dir / "task.md")
    case_data = json.loads(case_file.read_text(encoding="utf-8", errors="replace")) if case_file.is_file() else {}
    task_md = task_file.read_text(encoding="utf-8", errors="replace") if task_file.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)

    assets: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            assets.append(
                {
                    "path": str(p),
                    "rel_path": str(p.relative_to(input_dir)),
                    "size_bytes": p.stat().st_size,
                    "sha256": _sha256(p),
                    "dimensions": _img_dims(p),
                }
            )

    rounds = _normalize_rounds(case_data)
    exec_order = _topo_order(rounds)

    # Precompute ancestor confirmed edits for each round
    by_id = {r["round_id"]: r for r in rounds}
    for r in rounds:
        ancestors: List[Dict[str, str]] = []
        cur = r["base_version"]
        seen = set()
        chain: List[Dict[str, str]] = []
        while cur in by_id and cur not in seen:
            seen.add(cur)
            anc = by_id[cur]
            chain.append(
                {
                    "round_id": anc["round_id"],
                    "target_object": anc["target_object"],
                    "edit_instruction": anc["edit_instruction"],
                }
            )
            cur = anc["base_version"]
        ancestors = list(reversed(chain))
        r["inherited_confirmed_edits"] = ancestors

    return {
        "case_id": case_data.get("case_id") or "",
        "initial_versions": case_data.get("versions") or case_data.get("base_versions") or {},
        "rounds": rounds,
        "execution_order": exec_order,
        "output_contract": case_data.get("output_contract") or {},
        "input_assets": assets,
        "resources": _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {},
        "task_md_excerpt": task_md[:3000],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G03 local-edit case & build version DAG.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="/app/work/version_plan.json")
    args = parser.parse_args()

    plan = inspect_case(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote version_plan for case_id={plan['case_id']!r} order={plan['execution_order']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
