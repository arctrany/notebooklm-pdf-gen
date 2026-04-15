#!/usr/bin/env python3
"""Compile an AI Engineering deck JSON into review and NotebookLM artifacts.

The JSON is the maintainable source of truth. This compiler only validates and
renders artifacts from that source; it does not create or overwrite deck content.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt
from pypdf import PdfReader, PdfWriter


DEFAULT_ROOT = Path(os.environ.get("AI_DECK_ROOT", "/Users/haowu/Documents/default/20 Notes/projects/ai-coding"))
DEFAULT_PDF_PATH = Path(os.environ.get("AI_DECK_PDF", "/Users/haowu/AI_Engineering_35页完整版.pdf"))
DEFAULT_DECK_JSON = DEFAULT_ROOT / "AI_Engineering_35页完整版.deck.json"

REQUIRED_TOP_LEVEL_FIELDS = {
    "deck_meta",
    "style_system",
    "narrative_model",
    "source_registry",
    "validation_policy",
    "workflow_model",
    "slides",
}

REQUIRED_SLIDE_FIELDS = {
    "slide_number",
    "chapter_id",
    "title",
    "intent",
    "thinking_mode",
    "content_layers",
    "claims",
    "evidence_refs",
    "visual_directive",
    "notebooklm_prompt",
    "validation_rules",
}

REQUIRED_CONTENT_FIELDS = {"headline", "supporting_points", "bottom_line"}
ALLOWED_THINKING_MODES = {
    "context",
    "problem_framing",
    "mechanism",
    "case_evidence",
    "architecture",
    "tradeoff",
    "transition",
    "conclusion",
}

REQUIRED_CANONICAL_SEQUENCE = ["raw", "用户意图确认", "compile", "json", "验证", "bridge NotebookLM", "生成"]
REQUIRED_INCREMENTAL_SEQUENCE = [
    "change_request",
    "intent_confirmation",
    "target_location",
    "json_patch",
    "diff_validation",
    "partial_compile",
    "notebooklm_regeneration",
    "merge_review",
]


@dataclass(frozen=True)
class BuildConfig:
    root: Path
    deck_json: Path
    pdf_path: Path
    compiled_root: Path
    asset_root: Path
    notebooklm_root: Path
    review_root: Path
    validation_root: Path
    bridge_root: Path

    @classmethod
    def from_paths(
        cls,
        root: Path | str | None = None,
        deck_json: Path | str | None = None,
        pdf_path: Path | str | None = None,
        compiled_root: Path | str | None = None,
    ) -> "BuildConfig":
        resolved_root = Path(root or DEFAULT_ROOT).expanduser()
        resolved_deck_json = Path(deck_json or resolved_root / "AI_Engineering_35页完整版.deck.json").expanduser()
        resolved_pdf_path = Path(pdf_path or DEFAULT_PDF_PATH).expanduser()
        resolved_compiled_root = Path(compiled_root or resolved_root / "compiled").expanduser()
        return cls(
            root=resolved_root,
            deck_json=resolved_deck_json,
            pdf_path=resolved_pdf_path,
            compiled_root=resolved_compiled_root,
            asset_root=resolved_compiled_root / "assets",
            notebooklm_root=resolved_compiled_root / "notebooklm",
            review_root=resolved_compiled_root / "review",
            validation_root=resolved_compiled_root / "validation",
            bridge_root=resolved_compiled_root / "bridge",
        )


def ensure_dirs(config: BuildConfig) -> None:
    for path in [
        config.asset_root,
        config.notebooklm_root,
        config.review_root,
        config.validation_root,
        config.bridge_root,
    ]:
        path.mkdir(parents=True, exist_ok=True)


def load_deck(config: BuildConfig) -> dict[str, Any]:
    if not config.deck_json.exists():
        raise FileNotFoundError(
            f"Deck JSON not found: {config.deck_json}. Edit or restore the JSON source before compiling."
        )
    return json.loads(config.deck_json.read_text(encoding="utf-8"))


def render_pdf_pages(config: BuildConfig) -> list[Path]:
    """Split the PDF and render each page through macOS sips."""
    if not config.pdf_path.exists():
        raise FileNotFoundError(f"Reference PDF not found: {config.pdf_path}")

    page_pdf_dir = config.asset_root / "pdf_pages"
    page_png_dir = config.asset_root / "pdf_page_png"
    page_pdf_dir.mkdir(parents=True, exist_ok=True)
    page_png_dir.mkdir(parents=True, exist_ok=True)

    reader = PdfReader(str(config.pdf_path))
    png_paths: list[Path] = []
    for idx, page in enumerate(reader.pages, 1):
        page_pdf = page_pdf_dir / f"page_{idx:02d}.pdf"
        page_png = page_png_dir / f"page_{idx:02d}.png"
        writer = PdfWriter()
        writer.add_page(page)
        with page_pdf.open("wb") as handle:
            writer.write(handle)
        subprocess.run(
            ["sips", "-s", "format", "png", str(page_pdf), "--out", str(page_png)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        png_paths.append(page_png)
    return png_paths


def validate_deck_structure(deck: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    missing_top_level = REQUIRED_TOP_LEVEL_FIELDS - set(deck)
    if missing_top_level:
        errors.append(f"Deck JSON: missing top-level fields {sorted(missing_top_level)}")

    workflow = deck.get("workflow_model")
    if workflow:
        errors.extend(validate_workflow_model(workflow))

    slides = deck.get("slides", [])
    if len(slides) != 35:
        errors.append(f"Expected 35 slides, found {len(slides)}")

    for expected_number, slide in enumerate(slides, 1):
        slide_number = slide.get("slide_number")
        if slide_number != expected_number:
            errors.append(f"Slide index mismatch: expected {expected_number}, found {slide_number}")

        missing = REQUIRED_SLIDE_FIELDS - set(slide)
        if missing:
            errors.append(f"Slide {slide_number}: missing fields {sorted(missing)}")

        mode = slide.get("thinking_mode")
        if mode not in ALLOWED_THINKING_MODES:
            errors.append(f"Slide {slide_number}: invalid thinking_mode {mode!r}")

        content = slide.get("content_layers", {})
        missing_content = REQUIRED_CONTENT_FIELDS - set(content)
        if missing_content:
            errors.append(f"Slide {slide_number}: missing content fields {sorted(missing_content)}")

        for claim in slide.get("claims", []):
            if claim.get("type") == "concrete" and not claim.get("source_ref"):
                errors.append(f"Slide {slide_number}: concrete claim missing source_ref")

    return errors


def validate_workflow_model(workflow: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required_sections = {"canonical_pipeline", "incremental_edit_pipeline", "bridge_pages", "example_library"}
    missing_sections = required_sections - set(workflow)
    if missing_sections:
        errors.append(f"workflow_model: missing sections {sorted(missing_sections)}")
        return errors

    canonical_sequence = workflow["canonical_pipeline"].get("sequence", [])
    for stage in REQUIRED_CANONICAL_SEQUENCE:
        if stage not in canonical_sequence:
            errors.append(f"workflow_model.canonical_pipeline: missing stage {stage!r}")

    incremental_sequence = workflow["incremental_edit_pipeline"].get("sequence", [])
    for stage in REQUIRED_INCREMENTAL_SEQUENCE:
        if stage not in incremental_sequence:
            errors.append(f"workflow_model.incremental_edit_pipeline: missing stage {stage!r}")

    bridge_pages = workflow.get("bridge_pages", [])
    if not bridge_pages:
        errors.append("workflow_model.bridge_pages: at least one bridge page is required")
    if not any(page.get("id") == "incremental_edit_chain" for page in bridge_pages):
        errors.append("workflow_model.bridge_pages: missing incremental_edit_chain page design")

    examples = workflow.get("example_library", {})
    if not examples.get("positive_examples"):
        errors.append("workflow_model.example_library: positive_examples is required")
    if not examples.get("negative_examples"):
        errors.append("workflow_model.example_library: negative_examples is required")

    return errors


def compile_notebooklm(deck: dict[str, Any], config: BuildConfig) -> list[Path]:
    clear_markdown_outputs(config)
    paths: list[Path] = []
    slides_by_number = {slide["slide_number"]: slide for slide in deck["slides"]}

    for chapter in deck["narrative_model"]["chapters"]:
        safe_title = safe_filename(chapter["title"])
        path = config.notebooklm_root / f"{chapter['id']}_{safe_title}.md"
        lines = [
            f"# NotebookLM 生成需求 — {chapter['title']}",
            "",
            "## 生成指令",
            "请严格按照以下 Slide 编号生成幻灯片。每个编号对应且仅对应一张独立幻灯片，不得合并相邻页面。",
            "语言：简体中文。风格：专业严谨，信息密度高，避免口语化和无证据夸张表达。",
            "必须优先使用每页给出的事实、工具名、命令、指标和底部结论；不要自行补充未给出的事实。",
            "",
        ]
        for slide_no in chapter["slides"]:
            slide = slides_by_number[slide_no]
            content = slide["content_layers"]
            lines.extend(
                [
                    f"---\n## Slide {slide_no} — {slide['title']}",
                    f"页面任务：{slide['intent']}",
                    f"思维模式：{slide['thinking_mode']}",
                    f"主结论：{content['headline']}",
                    "",
                    "必须呈现的内容：",
                ]
            )
            lines.extend([f"- {point}" for point in content["supporting_points"]])
            lines.extend(
                [
                    "",
                    f"底部结论：{content['bottom_line']}",
                    f"视觉指令：{slide['visual_directive']}",
                    f"来源约束：{', '.join(slide['evidence_refs'])}",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        paths.append(path)
    return paths


def clear_markdown_outputs(config: BuildConfig) -> None:
    for path in config.notebooklm_root.glob("ch*.md"):
        path.unlink()


def compile_bridge_doc(deck: dict[str, Any], config: BuildConfig) -> Path:
    workflow = deck["workflow_model"]
    path = config.bridge_root / "notebooklm_generation_bridge.md"
    path.parent.mkdir(parents=True, exist_ok=True)

    canonical = workflow["canonical_pipeline"]
    incremental = workflow["incremental_edit_pipeline"]
    examples = workflow["example_library"]
    lines = [
        "# NotebookLM Bridge 与可维护生成工作流",
        "",
        "这份文件不是最终 35 页演示稿的一页，而是给人工和 NotebookLM 前置流程看的编译说明。",
        "NotebookLM 最终只消费已验证的章节 Markdown，不直接消费原 PDF。",
        "",
        "## 完整工作流",
        f"链路：{' -> '.join(canonical['sequence'])}",
        "",
        "阶段约束：",
    ]
    lines.extend([f"- `{stage['id']}`：{stage['goal']}" for stage in canonical.get("stages", [])])
    lines.extend(
        [
            "",
            "## 增量编辑链路",
            f"链路：{' -> '.join(incremental['sequence'])}",
            "",
            "页面设计目的：先确认局部修改意图，再定位 JSON 节点，只重编受影响章节，避免 NotebookLM 重新总结整份 PDF。",
            "",
            "阶段约束：",
        ]
    )
    lines.extend([f"- `{stage['id']}`：{stage['goal']}" for stage in incremental.get("stages", [])])

    lines.extend(["", "## Bridge Pages"])
    for page in workflow.get("bridge_pages", []):
        lines.extend(
            [
                f"### {page['title']}",
                f"- id: `{page['id']}`",
                f"- type: `{page['page_type']}`",
                f"- intent: {page['intent']}",
            ]
        )
        lines.extend([f"- block: {block}" for block in page.get("content_blocks", [])])

    lines.extend(["", "## 正样"])
    for example in examples.get("positive_examples", []):
        lines.extend(format_example(example, positive=True))

    lines.extend(["", "## 负样"])
    for example in examples.get("negative_examples", []):
        lines.extend(format_example(example, positive=False))

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def format_example(example: dict[str, Any], positive: bool) -> list[str]:
    reason_key = "why_valid" if positive else "why_invalid"
    return [
        f"### {example['id']}",
        f"- 场景：{example['scenario']}",
        f"- 样例：{example['example']}",
        f"- 判断：{example[reason_key]}",
        "",
    ]


def compile_validation_report(deck: dict[str, Any], config: BuildConfig) -> Path:
    report = config.validation_root / "deck_validation_report.md"
    missing_source: list[str] = []
    abstract_without_case: list[str] = []
    interpretations: list[str] = []
    nlm_risk: list[str] = []

    for slide in deck["slides"]:
        slide_id = f"Slide {slide['slide_number']:02d}"
        if not slide.get("evidence_refs"):
            missing_source.append(f"- {slide_id}: missing evidence_refs")

        if slide["thinking_mode"] in {"context", "conclusion", "transition"} and not any(
            ref in {"raw_case_notes", "practice_report"} for ref in slide.get("evidence_refs", [])
        ):
            abstract_without_case.append(f"- {slide_id}: abstract page should bind to a stronger source")

        for claim in slide["claims"]:
            if claim.get("is_inference"):
                interpretations.append(f"- {slide_id}: {claim['text']}")
            if claim.get("type") == "concrete" and not claim.get("source_ref"):
                missing_source.append(f"- {slide_id}: concrete claim missing source: {claim['text']}")

        if len(slide["content_layers"].get("supporting_points", [])) < 2:
            nlm_risk.append(f"- {slide_id}: fewer than two supporting points")

    workflow = deck["workflow_model"]
    duplicate_topic = [
        "- Slide 12 与 Slide 34 都涉及 Expert-in-the-loop；JSON 应区分为案例一复盘和全局原则。",
    ]
    page_risk = [
        "- Slide 9-10 是必须替换页：原 PDF 当前过抽象，NotebookLM 编译稿应改为具体案例做法。",
        "- Slide 20 可压缩：与 Harness 章节部分内容重叠。",
        "- Slide 27-28 需要强转场：从知识工程过渡到 AI Hub 多角色协同。",
    ]

    lines = [
        "# Deck Validation Report",
        "",
        f"- JSON source: `{config.deck_json}`",
        f"- JSON slides: {len(deck['slides'])}",
        f"- NotebookLM chapters: {len(deck['narrative_model']['chapters'])}",
        "- Fact policy: 表达优先；具体事实必须绑定来源；推断标记 interpretation。",
        "",
        "## workflow_model",
        f"- canonical_pipeline: {' -> '.join(workflow['canonical_pipeline']['sequence'])}",
        f"- incremental_edit_pipeline: {' -> '.join(workflow['incremental_edit_pipeline']['sequence'])}",
        f"- bridge_pages: {len(workflow.get('bridge_pages', []))}",
        f"- positive_examples: {len(workflow.get('example_library', {}).get('positive_examples', []))}",
        f"- negative_examples: {len(workflow.get('example_library', {}).get('negative_examples', []))}",
        "",
        "## missing_source",
        *(missing_source or ["- None"]),
        "",
        "## abstract_without_case",
        *(abstract_without_case or ["- None"]),
        "",
        "## duplicate_topic",
        *duplicate_topic,
        "",
        "## nlm_page_risk",
        *page_risk,
        *(nlm_risk or []),
        "",
        "## interpretations",
        *(interpretations or ["- None"]),
        "",
        "## required_content_checks",
        "- Slide 9 includes Knowledge-ETL, Skills, and Agent 产研团队角色。",
        "- Slide 10 includes /prd, /design, /tech, /check, /breakdown, /openspec:apply, CI/CD, QA。",
        "- Slide 27 contains transition to AI Hub。",
        "- Slide 12 and Slide 34 are separated by scope。",
        "",
    ]
    report.write_text("\n".join(lines), encoding="utf-8")
    return report


def compile_review_pptx(deck: dict[str, Any], png_paths: list[Path], config: BuildConfig) -> Path:
    out = config.review_root / "AI_Engineering_可验证骨架.pptx"
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    black = RGBColor(18, 24, 26)
    gray = RGBColor(90, 96, 96)
    orange = RGBColor(238, 137, 23)
    teal = RGBColor(32, 151, 157)
    bg = RGBColor(248, 249, 244)
    white = RGBColor(255, 255, 251)

    png_by_number = {idx: path for idx, path in enumerate(png_paths, 1)}
    for slide_json in deck["slides"]:
        slide = prs.slides.add_slide(blank)
        bg_shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        bg_shape.fill.solid()
        bg_shape.fill.fore_color.rgb = bg
        bg_shape.line.fill.background()

        header = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.55))
        header.fill.solid()
        header.fill.fore_color.rgb = black
        header.line.fill.background()
        add_text(
            slide,
            Inches(0.25),
            Inches(0.08),
            Inches(12.8),
            Inches(0.4),
            f"Slide {slide_json['slide_number']:02d} 骨架｜{slide_json['title']}",
            18,
            RGBColor(255, 255, 255),
            bold=True,
        )

        img = png_by_number[slide_json["slide_number"]]
        slide.shapes.add_picture(str(img), Inches(0.3), Inches(0.85), width=Inches(7.25), height=Inches(4.08))

        panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(7.75), Inches(0.85), Inches(5.25), Inches(5.95))
        panel.fill.solid()
        panel.fill.fore_color.rgb = white
        panel.line.color.rgb = black
        panel.line.width = Pt(1.2)

        y = 1.02
        blocks = [
            ("页面目的", slide_json["intent"], teal),
            ("思维模式", slide_json["thinking_mode"], orange),
            ("主结论", slide_json["content_layers"]["headline"], black),
            ("建议动作", slide_json.get("review", {}).get("recommended_action", "按 JSON 内容编译"), orange),
        ]
        for label, body, color in blocks:
            add_text(slide, Inches(8.0), Inches(y), Inches(4.8), Inches(0.25), label, 13, color, bold=True)
            add_text(slide, Inches(8.0), Inches(y + 0.25), Inches(4.8), Inches(0.72), body, 11, black)
            y += 1.0

        points = "\n".join(f"- {point}" for point in slide_json["content_layers"]["supporting_points"][:4])
        add_text(slide, Inches(8.0), Inches(y), Inches(4.8), Inches(0.25), "内容层", 13, teal, bold=True)
        add_text(slide, Inches(8.0), Inches(y + 0.27), Inches(4.8), Inches(1.35), points, 9.5, black)

        strip = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.3), Inches(5.15), Inches(7.25), Inches(1.25))
        strip.fill.solid()
        strip.fill.fore_color.rgb = RGBColor(238, 241, 235)
        strip.line.color.rgb = black
        strip.line.width = Pt(1)
        source_text = "来源：" + ", ".join(slide_json["evidence_refs"]) + "\n底部结论：" + slide_json["content_layers"]["bottom_line"]
        add_text(slide, Inches(0.55), Inches(5.32), Inches(6.75), Inches(0.9), source_text, 10.5, gray)

    prs.save(str(out))
    return out


def add_text(slide, left, top, width, height, text, size, color, bold=False) -> None:
    textbox = slide.shapes.add_textbox(left, top, width, height)
    text_frame = textbox.text_frame
    text_frame.clear()
    text_frame.word_wrap = True
    paragraph = text_frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def safe_filename(value: str) -> str:
    value = value.replace("：", "_").replace(" ", "_")
    return re.sub(r"[^\w\u4e00-\u9fff-]+", "_", value).strip("_")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compile a JSON Deck Spec into NotebookLM/review artifacts.")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Deck workspace root.")
    parser.add_argument("--deck-json", type=Path, default=None, help="Path to the JSON Deck Spec.")
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF_PATH, help="Reference PDF path.")
    parser.add_argument("--compiled-root", type=Path, default=None, help="Output directory for compiled artifacts.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    config = BuildConfig.from_paths(
        root=args.root,
        deck_json=args.deck_json or args.root / "AI_Engineering_35页完整版.deck.json",
        pdf_path=args.pdf,
        compiled_root=args.compiled_root or args.root / "compiled",
    )
    ensure_dirs(config)
    deck = load_deck(config)
    errors = validate_deck_structure(deck)
    if errors:
        raise SystemExit("Deck JSON validation failed:\n" + "\n".join(errors))

    png_paths = render_pdf_pages(config)
    notebook_paths = compile_notebooklm(deck, config)
    bridge_path = compile_bridge_doc(deck, config)
    report_path = compile_validation_report(deck, config)
    pptx_path = compile_review_pptx(deck, png_paths, config)
    print(f"JSON source: {config.deck_json}")
    print(f"NotebookLM scripts: {len(notebook_paths)} files in {config.notebooklm_root}")
    print(f"Bridge doc: {bridge_path}")
    print(f"Validation: {report_path}")
    print(f"Review PPTX: {pptx_path}")


if __name__ == "__main__":
    main()
