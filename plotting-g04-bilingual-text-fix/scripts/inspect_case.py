#!/usr/bin/env python3
"""
inspect_case.py — Stdlib-only Harbor case & environment resource inspector for
plotting-g04-bilingual-text-fix (challenge-f2630d48).

Safely inspects /input/case.json, task.md, and environment/resources.yaml without
printing any credentials or secret tokens.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _image_dimensions(path: Path) -> Optional[Tuple[int, int]]:
    try:
        if path.suffix.lower() == ".svg":
            root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
            wr = str(root.attrib.get("width") or "").replace("px", "").strip()
            hr = str(root.attrib.get("height") or "").replace("px", "").strip()
            if wr and hr:
                try:
                    return (int(float(wr)), int(float(hr)))
                except ValueError:
                    pass
            vb = root.attrib.get("viewBox")
            if vb:
                pts = re.split(r"[\s,]+", vb.strip())
                if len(pts) == 4:
                    return (int(float(pts[2])), int(float(pts[3])))
            return None
        data = path.read_bytes()
    except Exception:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return (w, h)
    if data[:2] == b"\xff\xd8":
        idx = 2
        n = len(data)
        while idx + 9 < n:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return (w, h)
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                idx += 2
                continue
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None


def _sanitize_resources(raw: str) -> Dict[str, Any]:
    """Extract non-secret model/tool/endpoint hints from resources.yaml text."""
    models: List[str] = []
    tools: List[str] = []
    endpoints: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ":" in s:
            k, v = s.split(":", 1)
            if SECRET_KEY_RE.search(k):
                continue
            val = v.strip().strip("\"'")
            if not val:
                continue
            kl = k.lower()
            if "model" in kl:
                models.append(val)
            elif "tool" in kl or "cmd" in kl or "script" in kl or "provider" in kl:
                tools.append(f"{k.strip()}: {val}")
            elif "url" in kl or "endpoint" in kl or "base" in kl:
                endpoints.append(val)
    return {
        "models": list(dict.fromkeys(models)),
        "tools": list(dict.fromkeys(tools)),
        "endpoints": list(dict.fromkeys(endpoints)),
    }


def _find_resources_yaml(input_dir: Path) -> Optional[Path]:
    candidates = [
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        input_dir / "resources.yaml",
        Path("/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def _infer_language_mode(case_data: Dict[str, Any], task_md: str) -> str:
    explicit = str(
        case_data.get("language")
        or case_data.get("target_language")
        or case_data.get("language_version")
        or case_data.get("lang")
        or ""
    ).strip().lower()
    if explicit:
        if any(k in explicit for k in ("bilingual", "bi", "en+zh", "zh+en", "双语", "中英")):
            return "bilingual"
        if any(k in explicit for k in ("zh", "cn", "chinese", "中文")):
            return "zh"
        if any(k in explicit for k in ("en", "english", "英文")):
            return "en"
    # Glossary-trap fix: explicit target-only requirements ALWAYS override generic bilingual glossary mentions
    low = task_md.lower()
    if re.search(r"(输出语言[：:]\s*英文|保持英文|仅英文|纯英文|英文版|english\s+only|target\s+language[：:]\s*en)", low):
        return "en"
    if re.search(r"(输出语言[：:]\s*中文|改为中文|仅中文|纯中文|中文版|chinese\s+only|target\s+language[：:]\s*zh)", low):
        return "zh"
    if re.search(r"(双语版|中英双语|中英对照版|bilingual\s+version|bilingual\s+output|bilingual)", low):
        return "bilingual"
    return "unspecified"


def _infer_bilingual_order(case_data: Dict[str, Any], task_md: str) -> str:
    explicit = str(case_data.get("bilingual_order") or "").strip().lower()
    if explicit in ("en_above_zh", "zh_above_en", "inline"):
        return explicit
    low = task_md.lower()
    if re.search(r"(中文在上|先中文后英文|zh.{0,6}above.{0,6}en)", low):
        return "zh_above_en"
    if re.search(r"(同行|并排|inline|括号对照)", low):
        return "inline"
    return "en_above_zh"


def _normalize_edits(case_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = (
        case_data.get("label_edits")
        or case_data.get("edits")
        or case_data.get("labels")
        or case_data.get("replacements")
        or case_data.get("glossary")
        or []
    )
    normalized: List[Dict[str, Any]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", str(k))
                normalized.append(item)
            else:
                normalized.append({"id": f"L{len(normalized)+1:02d}", "source_text": str(k), "target_text": str(v)})
        return normalized
    if isinstance(raw, list):
        for idx, item in enumerate(raw, 1):
            if isinstance(item, dict):
                rec = dict(item)
                rec.setdefault("id", rec.get("label_id") or f"L{idx:02d}")
                normalized.append(rec)
    return normalized


def inspect_case(input_dir: Path, case_path: Optional[Path] = None, task_path: Optional[Path] = None) -> Dict[str, Any]:
    case_file = case_path or (input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json")
    task_file = task_path or (input_dir / "task.md")

    case_data: Dict[str, Any] = {}
    if case_file.is_file():
        case_data = json.loads(case_file.read_text(encoding="utf-8", errors="replace"))

    task_md = task_file.read_text(encoding="utf-8", errors="replace") if task_file.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)
    resources_summary = _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {}

    images: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            dims = _image_dimensions(p)
            images.append(
                {
                    "path": str(p),
                    "rel_path": str(p.relative_to(input_dir)),
                    "size_bytes": p.stat().st_size,
                    "sha256": _sha256(p),
                    "dimensions": {"width": dims[0], "height": dims[1]} if dims else None,
                }
            )

    text_files: List[str] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv"}:
            text_files.append(str(p.relative_to(input_dir)))

    output_contract = case_data.get("output_contract") or {}
    font_req = case_data.get("font_requirements") or case_data.get("typography") or {}

    return {
        "case_id": case_data.get("case_id") or "",
        "language_mode": _infer_language_mode(case_data, task_md),
        "bilingual_order": _infer_bilingual_order(case_data, task_md),
        "font_requirements": font_req,
        "output_contract": output_contract,
        "label_edits": _normalize_edits(case_data),
        "source_images": images,
        "input_text_files": text_files,
        "resources": resources_summary,
        "task_md_excerpt": task_md[:3000],
        "raw_case_keys": sorted(case_data.keys()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 case inputs and resources.yaml safely.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json and task.md")
    parser.add_argument("--case-json", default=None, help="Optional explicit path to case.json")
    parser.add_argument("--task-md", default=None, help="Optional explicit path to task.md")
    parser.add_argument("--out", default="/app/work/case_brief.json", help="Output JSON brief path")
    args = parser.parse_args()

    brief = inspect_case(
        Path(args.input_dir),
        Path(args.case_json) if args.case_json else None,
        Path(args.task_md) if args.task_md else None,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote case brief for case_id={brief['case_id']!r} language_mode={brief['language_mode']} edits={len(brief['label_edits'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
