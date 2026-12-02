#!/usr/bin/env python3
"""Zero-dependency self-test for writing-17-tech-transfer."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-w17",
            "output_contract": {"required_fields": ["adapted_text", "adaptation_log"]},
        }), encoding="utf-8")
        (in_dir / "source.md").write_text(
            "In a pilot mouse model (n = 12), our photothermal nanoparticles (PCE = 48.5%) were associated with 65% tumor volume reduction.\n",
            encoding="utf-8",
        )

        run([sys.executable, str(SCRIPTS / "tech_transfer_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "transfer_digest.md").is_file()

        good = {
            "adapted_text": "在初步的小鼠模型动物实验（n = 12）中，该纳米颗粒实现了 48.5% 的光热转换效率（PCE），与肿瘤体积缩小 65% 相关，仍需进一步临床前验证。",
            "adaptation_log": [{"source_ref": "para_1", "decision": "keep", "rationale": "Preserved mouse-model scope, n=12, PCE=48.5%, and correlational wording."}],
        }
        (work / "good.json").write_text(json.dumps(good, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w17", "status": "success", **good,
            "sources": [{"file": "source.md"}], "uncertainty": [], "change_records": [{"action": "public_adaptation"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "tech_transfer_toolkit.py"), "--mode", "verify", "--index", str(work / "source_index.json"),
             "--bundle", str(work / "good.json"), "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: dropped mouse-model qualifier + sensational overclaim '彻底治愈'
        bad = {"adapted_text": "该技术已实现百分百有效彻底治愈癌症，无需任何进一步测试。", "adaptation_log": [{"source_ref": "p1", "decision": "compress", "rationale": "bad"}]}
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "tech_transfer_toolkit.py"), "--mode", "verify", "--index", str(work / "source_index.json"), "--bundle", str(work / "bad.json")], expect=1)

    print("ALL WRITING-17 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
