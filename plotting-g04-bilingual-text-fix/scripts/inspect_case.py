#!/usr/bin/env python3
"""
inspect_case.py (v2) — Stdlib-only Harbor case & environment resource inspector for
plotting-g04-bilingual-text-fix (challenge-f2630d48).

Key v2 upgrades:
  - Fixed language-mode inference precedence: explicit target-only requirements
    (仅英文/纯英文/保持英文/英文版/english only -> en; 仅中文/纯中文/改为中文/中文版 -> zh)
    ALWAYS override generic mentions of a bilingual glossary (中英对照表/中英文对照表).
  - Detects bilingual_order (en_above_zh | zh_above_en | inline).
  - Parses contract_keys and required_output_files from BOTH case.json and task.md.
  - Reads .svg dimensions from width/height/viewBox in addition to PNG/JPEG headers.
  - Never prints or leaks secrets from environment/resources.yaml.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|credential|auth)", re.I)
OUTPUT_FILE_RE = re.compile(r"(/app/output/[A-Za-z0-9_.\-/]+\.(?:png|jpg|jpeg|webp|svg|json|md|pdf))", re.I)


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
            try:
                if wr and hr:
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
        return struct.unpack(">II", data[16:24])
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
    models: List[str] = []
    tools: List[str] = []
    endpoints: List[str] = []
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
        kl = k.lower()
        if "model" in kl:
            models.append(val)
        elif any(t in kl for t in ("tool", "cmd", "script", "provider")):
            tools.append(f"{k.strip()}: {val}")
        elif any(t in kl for t in ("url", "endpoint", "base")):
            endpoints.append(val)
    return {
        "models": list(dict.fromkeys(models)),
        "tools": list(dict.fromkeys(tools)),
        "endpoints": list(dict.fromkeys(endpoints)),
    }


def _find_resources_yaml(input_dir: Path) -> Optional[Path]:
    for p in (
        input_dir.parent / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yaml",
        input_dir / "resources.yaml",
        Path("/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ):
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

    low = task_md.lower()
    # Explicit target-only directives take STRICT precedence over mentions of a bilingual glossary!
    if re.search(r"(仅英文|纯英文|保持英文|英文版(?:本)?|english\s+only|keep\s+(?:in\s+)?english|输出语言[：:]\s*(?:英文|en)|target\s+language[：:]\s*en)", low):
        return "en"
    if re.search(r"(仅中文|纯中文|改为中文|中文版(?:本)?|chinese\s+only|translate\s+to\s+chinese|输出语言[：:]\s*(?:中文|zh)|target\s+language[：:]\s*zh)", low):
        return "zh"
    if re.search(r"(双语版(?:本)?|中英双语|中英对照版本|bilingual\s+(?:version|output|labels?|layout)|output\s+bilingual)", low):
        return "bilingual"
    # Fallback without glossary trap: strip "中英文对照表"/"中英对照表" before checking generic bilingual words
    cleaned = re.sub(r"中英(?:文)?对照表|glossary|translation\s+table", "", low)
    if re.search(r"(双语|bilingual|en\s*\+\s*zh|zh\s*\+\s*en)", cleaned):
        return "bilingual"
    return "unspecified"


def _infer_bilingual_order(case_data: Dict[str, Any], task_md: str) -> str:
    explicit = str(case_data.get("bilingual_order") or case_data.get("label_order") or "").strip().lower()
    if explicit in ("en_above_zh", "zh_above_en", "inline"):
        return explicit
    low = task_md.lower()
    if re.search(r"(中文在上|zh[_\s]?first|chinese\s+(?:above|first|on\s+top))", low):
        return "zh_above_en"
    if re.search(r"(同行|并列|inline|same\s+line)", low):
        return "inline"
    return "en_above_zh"


def _extract_contract_info(case_data: Dict[str, Any], task_md: str) -> Tuple[List[str], List[str]]:
    keys: Set[str] = set()
    req_files: List[str] = []
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "mandatory_fields", "required"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        for k in ("required_files", "files"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    fp = x["path"] if isinstance(x, dict) and "path" in x else str(x)
                    if fp and fp not in req_files:
                        req_files.append(fp)
    elif isinstance(oc, list):
        for x in oc:
            keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
    for m in OUTPUT_FILE_RE.finditer(task_md):
        if m.group(1) not in req_files:
            req_files.append(m.group(1))
    return sorted(keys), req_files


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

    case_data: Dict[str, Any] = json.loads(case_file.read_text(encoding="utf-8", errors="replace")) if case_file.is_file() else {}
    task_md = task_file.read_text(encoding="utf-8", errors="replace") if task_file.is_file() else ""
    res_yaml = _find_resources_yaml(input_dir)
    resources_summary = _sanitize_resources(res_yaml.read_text(encoding="utf-8", errors="replace")) if res_yaml else {}

    images: List[Dict[str, Any]] = []
    text_files: List[str] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        sfx = p.suffix.lower()
        if sfx in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            dims = _image_dimensions(p)
            images.append({
                "path": str(p.resolve()),
                "rel_path": str(p.relative_to(input_dir)),
                "size_bytes": p.stat().st_size,
                "sha256": _sha256(p),
                "dimensions": {"width": dims[0], "height": dims[1]} if dims else None,
            })
        elif sfx in {".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv"}:
            text_files.append(str(p.relative_to(input_dir)))

    contract_keys, req_files = _extract_contract_info(case_data, task_md)
    return {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "language_mode": _infer_language_mode(case_data, task_md),
        "bilingual_order": _infer_bilingual_order(case_data, task_md),
        "font_requirements": case_data.get("font_requirements") or case_data.get("typography") or {},
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": contract_keys,
        "required_output_files": req_files,
        "label_edits": _normalize_edits(case_data),
        "source_images": images,
        "input_text_files": text_files,
        "resources": resources_summary,
        "task_md_excerpt": task_md[:3000],
        "raw_case_keys": sorted(case_data.keys()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 case inputs and resources.yaml safely (v2).")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--case-json", default=None)
    parser.add_argument("--task-md", default=None)
    parser.add_argument("--out", default="/app/work/case_brief.json")
    args = parser.parse_args()

    brief = inspect_case(
        Path(args.input_dir),
        Path(args.case_json) if args.case_json else None,
        Path(args.task_md) if args.task_md else None,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote G04 v2 brief case_id={brief['case_id']!r} lang={brief['language_mode']} order={brief['bilingual_order']} edits={len(brief['label_edits'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
