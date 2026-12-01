"""研究报告：来源登记 / 校验 / 渲染（Day38）。

核心防幻觉设计：来源表由代码根据工具结果（Observation.sources）去重生成 S1…Sn，
LLM 只能引用这些编号；不存在的编号在 `validate_draft` 里被剔除，无来源的发现降级
为 `open_questions`，而不是删除（可能是有效推断，但必须标记为待核实）。
"""

from app.agent.schemas import (
    Observation,
    ReportSource,
    ResearchReport,
    ResearchReportDraft,
)


def _norm_src(x: str) -> str:
    """容错：模型可能写成 "S1" 或 "[S1]"，统一去方括号再比对。"""
    return x.strip().strip("[]")


def build_source_table(observations: list[Observation]) -> list[ReportSource]:
    """从 observations 去重生成来源表；顺序即编号顺序，保证可复现。"""
    seen: dict[tuple[str, str], ReportSource] = {}
    for o in observations:
        for s in o.sources:
            key = (s.kind, s.ref)
            if key not in seen:
                seen[key] = ReportSource(
                    id=f"S{len(seen) + 1}", kind=s.kind, ref=s.ref, title=s.title
                )
    return list(seen.values())


def validate_draft(draft: ResearchReportDraft, table: list[ReportSource]) -> ResearchReport:
    """校验编号：剔除不存在的 Sx；无来源的发现降级为 open_questions。"""
    valid = {s.id for s in table}
    findings, questions = [], list(draft.open_questions)
    for f in draft.findings:
        ids = [i for i in (_norm_src(x) for x in f.sources) if i in valid]
        if ids:
            findings.append(f.model_copy(update={"sources": ids}))
        else:
            questions.append(f"（无可靠来源，待核实）{f.claim}")
    used = {i for f in findings for i in f.sources}
    return ResearchReport(
        **draft.model_dump(exclude={"findings", "open_questions"}),
        findings=findings,
        open_questions=questions,
        sources=[s for s in table if s.id in used],
    )


def render_markdown(r: ResearchReport) -> str:
    """结论在前的 Markdown：结论 → 发现（带 [Sx]）→ 冲突 → 待确认 → 来源表。"""
    lines = [f"# {r.title}", "", "## 结论", r.summary, "", "## 发现"]
    lines += [
        f"{i}. {f.claim} " + " ".join(f"[{s}]" for s in f.sources)
        for i, f in enumerate(r.findings, 1)
    ]
    if r.conflicts:
        lines += ["", "## 来源之间的冲突", *[f"- {c}" for c in r.conflicts]]
    if r.open_questions:
        lines += ["", "## 待确认问题", *[f"- {q}" for q in r.open_questions]]
    lines += ["", "## 来源"]
    lines += [f"- [{s.id}] ({s.kind}) {s.title} — {s.ref}" for s in r.sources]
    return "\n".join(lines)
