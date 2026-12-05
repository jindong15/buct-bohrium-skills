#!/usr/bin/env python3
"""Zero-dependency self-test for writing-ai-fidelity-rewriter (builds .docx only in tempfile)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _make_test_docx(path: Path) -> None:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:r><w:t>编辑说明：请重点关注 E01 的现状边界与 E02 的数值引用（本段未高亮，仅供说明）。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>[E01] </w:t></w:r>'
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>本系统目前仍处于概念方案阶段，阈值尚待冻结，尚未开展现场测试。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>[E02] </w:t></w:r>'
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>然而值得一提的是，该方案在高达 93.5% 的场景中展现出了卓越的性能提升 [1]。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>[E03] </w:t></w:r>'
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>除了种子质量这一例外之外，其余性状的分布模式与零模型预期高度相关 [2]。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>未编号只读上下文段落：不应进入改写清单。</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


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

        (in_dir / "input.json").write_text(json.dumps({"case_id": "self-test-ai-e194e609"}), encoding="utf-8")
        _make_test_docx(in_dir / "manuscript.docx")

        run([sys.executable, str(SCRIPTS / "extract_rewrite_targets.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        idx = json.loads((work / "targets_index.json").read_text(encoding="utf-8"))
        # Verify duplicate mention of E01 in unhighlighted instruction does not create E01_xx
        assert idx["target_ids"] == ["E01", "E02", "E03"], f"Got {idx['target_ids']}"
        assert idx["readonly_count"] == 2, f"Expected 2 readonly paragraphs, got {idx['readonly_count']}"
        assert "manuscript.docx" in (idx.get("source_hashes") or {})
        assert len((work / "rewrite_digest.md").read_bytes()) <= 3000

        # Valid: E01 honest keep, E02 bloated "然而值得一提的是..." cleaned cleanly, E03 exception & correlational strength preserved
        good = {
            "case_id": "self-test-ai-e194e609",
            "result": {
                "passages": [
                    {
                        "target_id": "E01",
                        "problem_diagnosed": "None (already concise and explicit)",
                        "paragraph_function": "State conceptual phase and pending freeze status",
                        "original_text": idx["targets"][0]["original_text"],
                        "replacement_text": "本系统目前仍处于概念方案阶段，阈值尚待冻结，尚未开展现场测试。",
                        "kept_unchanged_with_reason": True,
                        "keep_reason": "Already concise and explicitly states conceptual/unstarted status.",
                        "fidelity_checklist": {
                            "research_status_preserved": "Conceptual & unstarted status preserved verbatim",
                            "numbers_and_exceptions_preserved": "N/A",
                        },
                    },
                    {
                        "target_id": "E02",
                        "problem_diagnosed": "Empty contrast wrapper ('然而值得一提的是')",
                        "paragraph_function": "Report performance gain across evaluated scenarios",
                        "original_text": idx["targets"][1]["original_text"],
                        "replacement_text": "在测试场景中，该方案性能提升达 93.5% [1]。",
                        "kept_unchanged_with_reason": False,
                        "fidelity_checklist": {
                            "numbers_and_exceptions_preserved": "Retained 93.5%",
                            "citations_and_comparators_preserved": "Retained [1]",
                        },
                    },
                    {
                        "target_id": "E03",
                        "problem_diagnosed": "Verbose exception phrasing",
                        "paragraph_function": "Report trait correlation vs null model with seed-mass exception",
                        "original_text": idx["targets"][2]["original_text"],
                        "replacement_text": "除种子质量外，其余性状分布模式均与零模型预期相关 [2]。",
                        "kept_unchanged_with_reason": False,
                        "fidelity_checklist": {
                            "numbers_and_exceptions_preserved": "Retained seed-mass exception",
                            "claim_strength_and_scope_preserved": "Preserved correlational framing and [2]",
                        },
                    },
                ]
            },
            "evidence": ["manuscript.docx", idx["source_hashes"]["manuscript.docx"]],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_fidelity_rewrites.py"), "--index", str(work / "targets_index.json"), "--result", str(out / "result.json")], expect=0)

        # Negative test: turning conceptual E01 into "已完成实验验证" + dropping [1] from E02 -> rc=1
        bad = {
            "case_id": "self-test-ai-e194e609",
            "result": {
                "passages": [
                    {"target_id": "E01", "replacement_text": "该系统已完成实验验证并证实了该方案。", "fidelity_checklist": {"a": "1", "b": "2"}},
                    {"target_id": "E02", "replacement_text": "性能提升达 93.5%。", "fidelity_checklist": {"a": "1", "b": "2"}},
                    {"target_id": "E03", "replacement_text": "除种子质量外，其余性状均与零模型预期相关 [2]。", "fidelity_checklist": {"a": "1", "b": "2"}},
                ]
            },
            "evidence": [], "status": "success", "uncertainties": [],
        }
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_fidelity_rewrites.py"), "--index", str(work / "targets_index.json"), "--result", str(work / "bad.json")], expect=1)

    print("ALL AI-FIDELITY-REWRITER SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
