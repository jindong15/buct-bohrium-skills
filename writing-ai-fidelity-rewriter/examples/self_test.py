#!/usr/bin/env python3
"""Zero-dependency self-test for writing-ai-fidelity-rewriter v4 (builds .docx only in tempfile)."""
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
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>然而值得一提的是，主要原因包括：1) 光热效率达 93.5%；2) 在 808 nm 下稳定工作 (Smith &amp; Lee, 2020; Chen et al., 2021a) [1]。</w:t></w:r></w:p>'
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
        (in_dir / "common").mkdir(parents=True)
        work.mkdir(); out.mkdir()

        (in_dir / "common" / "output-requirements.md").write_text("Deliver passages[] with replacement_text and fidelity_checklist.\n", encoding="utf-8")
        (in_dir / "input.json").write_text(json.dumps({"case_id": "self-test-ai-e194e609-v4"}), encoding="utf-8")
        _make_test_docx(in_dir / "manuscript.docx")

        run([sys.executable, str(SCRIPTS / "extract_rewrite_targets.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        idx = json.loads((work / "targets_index.json").read_text(encoding="utf-8"))
        assert idx["target_ids"] == ["E01", "E02", "E03"], f"Got {idx['target_ids']}"
        assert idx["readonly_count"] == 2, f"Expected 2 readonly paragraphs, got {idx['readonly_count']}"
        assert "output-requirements.md" in (idx.get("output_contract_excerpt") or "")
        e02 = idx["targets"][1]
        assert "93.5%" in e02["protected_substantive_numbers"] and "808" in e02["protected_substantive_numbers"]
        assert "1" not in e02["protected_substantive_numbers"]
        assert any("Smith & Lee, 2020; Chen et al., 2021a" in c for c in e02["protected_citations"]), e02["protected_citations"]
        assert len((work / "rewrite_digest.md").read_bytes()) <= 3000

        # Valid: E01 honest keep, E02 strips "1) ... 2) ..." AI list wrapper & bloat while keeping 93.5%, 808 nm & citations!
        good = {
            "case_id": "self-test-ai-e194e609-v4",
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
                        "problem_diagnosed": "Empty contrast wrapper + mechanical enumerated list",
                        "paragraph_function": "Report efficiency and stability with citations",
                        "original_text": e02["original_text"],
                        "replacement_text": "该方案在 808 nm 条件下可稳定实现 93.5% 的光热效率 (Smith & Lee, 2020; Chen et al., 2021a) [1]。",
                        "kept_unchanged_with_reason": False,
                        "fidelity_checklist": {
                            "numbers_and_exceptions_preserved": "Retained 93.5% and 808 nm",
                            "citations_and_comparators_preserved": "Retained Author-Year and [1]",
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
        rep = json.loads(run([sys.executable, str(SCRIPTS / "verify_fidelity_rewrites.py"), "--index", str(work / "targets_index.json"), "--result", str(out / "result.json")], expect=0).stdout)
        assert rep["passed"] is True

        # Check residual AI-bloat wrapper emits non-blocking warning (rc=0)
        bloat_warn = json.loads(json.dumps(good))
        bloat_warn["result"]["passages"][1]["replacement_text"] = "值得注意的是，该方案在 808 nm 条件下可稳定实现 93.5% 的光热效率 (Smith & Lee, 2020; Chen et al., 2021a) [1]。"
        (work / "bloat_warn.json").write_text(json.dumps(bloat_warn, ensure_ascii=False), encoding="utf-8")
        rep_w = json.loads(run([sys.executable, str(SCRIPTS / "verify_fidelity_rewrites.py"), "--index", str(work / "targets_index.json"), "--result", str(work / "bloat_warn.json")], expect=0).stdout)
        assert any("AI-bloat" in w for w in rep_w["warnings"]), rep_w["warnings"]

        # Negative test: turning conceptual E01 into "已完成实验验证" + dropping 93.5% and [1] from E02 -> rc=1
        bad = {
            "case_id": "self-test-ai-e194e609-v4",
            "result": {
                "passages": [
                    {"target_id": "E01", "replacement_text": "该系统已完成实验验证并证实了该方案。", "fidelity_checklist": {"a": "1", "b": "2"}},
                    {"target_id": "E02", "replacement_text": "该方案在 808 nm 下稳定工作 (Smith & Lee, 2020; Chen et al., 2021a)。", "fidelity_checklist": {"a": "1", "b": "2"}},
                    {"target_id": "E03", "replacement_text": "除种子质量外，其余性状均与零模型预期相关 [2]。", "fidelity_checklist": {"a": "1", "b": "2"}},
                ]
            },
            "evidence": [], "status": "success", "uncertainties": [],
        }
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        rep_b = json.loads(run([sys.executable, str(SCRIPTS / "verify_fidelity_rewrites.py"), "--index", str(work / "targets_index.json"), "--result", str(work / "bad.json")], expect=1).stdout)
        eblob = "\n".join(rep_b["errors"])
        assert "MAJOR FIDELITY ERROR" in eblob and "93.5%" in eblob and "[1]" in eblob, eblob

    print("ALL AI-FIDELITY-REWRITER V4 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
