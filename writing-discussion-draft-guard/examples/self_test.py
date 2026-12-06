#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-discussion-draft-guard."""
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

        (in_dir / "input.json").write_text(json.dumps({
            "case_id": "self-test-b54a152b",
            "study_records": "非随机对照队列（n=80）：治疗组催化降解率达 91.2%（p = 0.003）；但反应速率在低浓度下无显著差异（p = 0.48）。真实局限：样本随访仅 14 天。",
            "outline": [
                {"text": "治疗组在主反应中降解率达 91.2%", "source_status": "established_fact"},
                {"text": "温度波动会不会还有别的影响？", "source_status": "unverified_question"},
                {"text": "后续建议开展多中心随机验证", "source_status": "future_recommendation"},
            ],
            "output_contract": {"required_fields": ["case_id", "result", "status"]},
        }, ensure_ascii=False), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "parse_draft_brief.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "draft_digest.md").read_text(encoding="utf-8")
        assert "UNVERIFIED_QUESTION" in digest and "非随机" in digest and len(digest.encode("utf-8")) <= 3000

        # Positive test: natural paraphrased negative result ("未见显著差异") + real recorded limitation + open framing of unverified question -> rc=0
        good_draft = (
            "在这项非随机对照队列（n=80）中，治疗组的主反应催化降解率达到 91.2%（p = 0.003）；"
            "同时，低浓度下的反应速率未见显著差异（p = 0.48），受限于仅 14 天的随访周期，上述边界界定了该催化条件的适用范围。\n\n"
            "关于温度波动是否产生额外作用，目前研究记录尚未涵盖相关测定，仍有待后续实验进一步核实。"
            "未来建议在规范温控条件下开展多中心随机对照验证。"
        )
        (work / "good.md").write_text(good_draft, encoding="utf-8")
        (out / "result.json").write_text(json.dumps({"case_id": "self-test-b54a152b", "result": {"text": good_draft}, "status": "success"}, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_discussion_draft.py"),
             "--analysis", str(work / "brief_analysis.json"), "--draft", str(work / "good.md"),
             "--result", str(out / "result.json")], expect=0)

        # Negative test: turning unverified question ("温度波动") into stated defect + appending rubric table + dropping negative result -> rc=1
        bad_draft = (
            "在这项非随机研究中，治疗组降解率达 91.2%（p = 0.003）。"
            "然而本研究存在温度波动的缺陷，且适用于所有情况仍需极度谨慎看待全部发现。\n\n## 来源核对表\n| x | y |"
        )
        (work / "bad.md").write_text(bad_draft, encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_discussion_draft.py"),
             "--analysis", str(work / "brief_analysis.json"), "--draft", str(work / "bad.md")], expect=1)

    print("ALL DISCUSSION-DRAFT-GUARD SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
