#!/usr/bin/env python3
"""Zero-dependency self-test for writing-ai-context-judge v4 (synthesizes .docx inside tempfile only)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _make_test_docx(path: Path) -> None:
    # Include 15 Methods paragraphs before Discussion/Limitations/Ethics to test multi-bucket anchor coverage!
    methods_paras = "".join(
        f'<w:p><w:r><w:t>方法第 {i} 步：记录样本分组与检测参数。</w:t></w:r></w:p>'
        for i in range(1, 16)
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Methods</w:t></w:r></w:p>'
        f'{methods_paras}'
        '<w:p><w:r><w:t>本队列仅纳入单中心回顾性病例，相关候选 C01-1 见下文高亮段（本段未高亮）。</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Discussion and Limitations</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>[C01-1] </w:t></w:r>'
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>值得注意的是，不仅体现了优势，而且具有深远意义。</w:t></w:r>'
        '<w:r><w:t> 本队列仅纳入单中心病例。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>[C01-2] </w:t></w:r>'
        '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>仅限于非随机观察队列，不能据此推断临床因果。</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Ethics</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>伦理声明：本研究受试者数据均经脱敏并获得知情同意。</w:t></w:r></w:p>'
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

        (in_dir / "common" / "output-requirements.md").write_text("Strict binary verdict only per candidate.\n", encoding="utf-8")
        (in_dir / "input.json").write_text(json.dumps({"case_id": "self-test-ai-53cb5f80-v4"}), encoding="utf-8")
        _make_test_docx(in_dir / "C01_sample.docx")

        summary = json.loads(run([sys.executable, str(SCRIPTS / "extract_docx_candidates.py"), "--input-dir", str(in_dir), "--out-dir", str(work)]).stdout)
        idx = json.loads((work / "candidates_index.json").read_text(encoding="utf-8"))
        assert idx["candidate_ids"] == ["C01-1", "C01-2"], idx
        assert "C01_sample.docx" in (idx.get("source_hashes") or {})
        assert "output-requirements.md" in (idx.get("output_contract_excerpt") or "")
        # Multi-bucket sampling must include BOTH early methods AND late discussion/ethics despite 15 methods paragraphs!
        buckets = set(summary.get("distant_buckets") or [])
        assert {"methods", "discussion", "ethics"}.issubset(buckets), f"Missing distant buckets: {buckets}"
        assert "值得注意的是" in idx["candidates"][0]["highlighted_span"]
        assert len((work / "judge_digest.md").read_bytes()) <= 3000

        good = {
            "case_id": "self-test-ai-53cb5f80-v4",
            "result": {
                "judgments": [
                    {
                        "candidate_id": "C01-1",
                        "observed_feature": "空泛对比强调连接包装",
                        "verdict": "应修改",
                        "context_function": "纯修饰过渡，不承担实质研究信息",
                        "traceable_evidence": "原句“值得注意的是，不仅体现了优势，而且具有深远意义。”紧邻仅单中心病例描述。",
                        "handling_direction": "删去空泛赞叹包装，保留后句单中心病例范围。",
                    },
                    {
                        "candidate_id": "C01-2",
                        "observed_feature": "限定与否定表述",
                        "verdict": "应保留",
                        "context_function": "界定研究设计适用边界与因果禁区",
                        "traceable_evidence": "原句“仅限于非随机观察队列，不能据此推断临床因果。”",
                        "handling_direction": "必须保留非随机设计限定与非因果边界。",
                    },
                ]
            },
            "evidence": ["C01_sample.docx", idx["source_hashes"]["C01_sample.docx"]],
            "status": "success",
            "uncertainties": [],
        }
        (out / "result.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        rep = json.loads(run([sys.executable, str(SCRIPTS / "verify_context_judgments.py"), "--index", str(work / "candidates_index.json"), "--result", str(out / "result.json")], expect=0).stdout)
        assert rep["warning_count"] == 0, f"Unexpected warnings: {rep['warnings']}"

        # Negative test: non-binary verdict + missing C01-2 -> rc=1
        bad = {
            "case_id": "self-test-ai-53cb5f80-v4",
            "result": {"judgments": [{"candidate_id": "C01-1", "observed_feature": "x", "verdict": "建议微调", "context_function": "x", "traceable_evidence": "x", "handling_direction": "x"}]},
            "evidence": [], "status": "success", "uncertainties": [],
        }
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_context_judgments.py"), "--index", str(work / "candidates_index.json"), "--result", str(work / "bad.json")], expect=1)

    print("ALL AI-CONTEXT-JUDGE V4 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
