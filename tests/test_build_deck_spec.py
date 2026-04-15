from __future__ import annotations

import importlib.util
import sys
from copy import deepcopy
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build_deck_spec.py"
spec = importlib.util.spec_from_file_location("build_deck_spec", SCRIPT_PATH)
build_deck_spec = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules["build_deck_spec"] = build_deck_spec
spec.loader.exec_module(build_deck_spec)


def make_slide(number: int) -> dict:
    return {
        "slide_number": number,
        "chapter_id": "ch1",
        "title": f"Slide {number}",
        "intent": "验证页面结构。",
        "thinking_mode": "context",
        "content_layers": {
            "headline": "页面主结论",
            "supporting_points": ["支撑点一", "支撑点二"],
            "bottom_line": "底部结论",
        },
        "claims": [
            {
                "text": "事实声明",
                "type": "concrete",
                "source_ref": "raw_case_notes",
                "confidence": "high",
                "is_inference": False,
            }
        ],
        "evidence_refs": ["raw_case_notes"],
        "visual_directive": "使用结构图。",
        "notebooklm_prompt": "按结构生成。",
        "validation_rules": ["必须有来源。"],
    }


def make_workflow_model() -> dict:
    return {
        "canonical_pipeline": {
            "name": "完整生成工作流",
            "sequence": [
                "raw",
                "用户意图确认",
                "compile",
                "json",
                "验证",
                "bridge NotebookLM",
                "生成",
            ],
            "stages": [
                {"id": "raw", "goal": "接收原始材料。"},
                {"id": "intent_confirmation", "goal": "确认用户真实编辑意图。"},
                {"id": "compile", "goal": "编译为结构化内容。"},
                {"id": "json", "goal": "形成唯一可维护 JSON 源。"},
                {"id": "validation", "goal": "执行结构、事实和风格校验。"},
                {"id": "notebooklm_bridge", "goal": "生成 NotebookLM 可消费脚本。"},
                {"id": "generation", "goal": "生成最终 PDF。"},
            ],
        },
        "incremental_edit_pipeline": {
            "name": "增量编辑链路",
            "sequence": [
                "change_request",
                "intent_confirmation",
                "target_location",
                "json_patch",
                "diff_validation",
                "partial_compile",
                "notebooklm_regeneration",
                "merge_review",
            ],
            "stages": [
                {"id": "change_request", "goal": "接收局部修改请求。"},
                {"id": "intent_confirmation", "goal": "确认修改范围与事实边界。"},
                {"id": "target_location", "goal": "定位章节、页面、block 和 claim。"},
                {"id": "json_patch", "goal": "只修改 JSON 源。"},
                {"id": "diff_validation", "goal": "校验差异没有破坏事实来源。"},
                {"id": "partial_compile", "goal": "只重编受影响章节。"},
                {"id": "notebooklm_regeneration", "goal": "只重生相关 PDF 分片。"},
                {"id": "merge_review", "goal": "合并并输出复查证据。"},
            ],
        },
        "bridge_pages": [
            {
                "id": "bridge_workflow",
                "title": "完整生成工作流",
                "page_type": "workflow",
                "intent": "让 NotebookLM 只消费已验证脚本，而不是直接总结 raw PDF。",
                "content_blocks": ["raw -> 用户意图确认 -> compile -> json -> 验证 -> bridge NotebookLM -> 生成"],
            },
            {
                "id": "incremental_edit_chain",
                "title": "增量编辑链路",
                "page_type": "workflow",
                "intent": "支持局部修改、局部验证、局部重编译。",
                "content_blocks": ["change_request -> intent_confirmation -> target_location -> json_patch"],
            },
        ],
        "example_library": {
            "positive_examples": [
                {
                    "id": "pos_json_patch",
                    "scenario": "第 9 页补充具体命令和角色。",
                    "example": "只更新 slide 9 的 content_layers 和 claims，保留 source_ref。",
                    "why_valid": "修改点可定位、事实有来源、可局部编译。",
                }
            ],
            "negative_examples": [
                {
                    "id": "neg_hardcoded_compiler",
                    "scenario": "把 slide 内容写死进 Python。",
                    "example": "脚本内维护 slides = [...]。",
                    "why_invalid": "破坏 JSON 单一事实源，后续不可验证。",
                }
            ],
        },
    }


def make_deck() -> dict:
    return {
        "deck_meta": {"title": "测试 Deck"},
        "style_system": {},
        "narrative_model": {"chapters": [{"id": "ch1", "title": "章节", "slides": list(range(1, 36))}]},
        "source_registry": {"raw_case_notes": {"type": "text"}},
        "validation_policy": {},
        "workflow_model": make_workflow_model(),
        "slides": [make_slide(i) for i in range(1, 36)],
    }


def test_validation_requires_workflow_model() -> None:
    deck = make_deck()
    deck.pop("workflow_model")

    errors = build_deck_spec.validate_deck_structure(deck)

    assert any("workflow_model" in error for error in errors)


def test_validation_accepts_workflow_model_with_incremental_chain_and_examples() -> None:
    errors = build_deck_spec.validate_deck_structure(make_deck())

    assert errors == []


def test_bridge_doc_contains_workflow_incremental_chain_and_examples(tmp_path: Path) -> None:
    config = build_deck_spec.BuildConfig.from_paths(
        root=tmp_path,
        deck_json=tmp_path / "deck.json",
        pdf_path=tmp_path / "deck.pdf",
        compiled_root=tmp_path / "compiled",
    )

    path = build_deck_spec.compile_bridge_doc(deepcopy(make_deck()), config)
    text = path.read_text(encoding="utf-8")

    assert "raw -> 用户意图确认 -> compile -> json -> 验证 -> bridge NotebookLM -> 生成" in text
    assert "增量编辑链路" in text
    assert "正样" in text
    assert "负样" in text
    assert "neg_hardcoded_compiler" in text
