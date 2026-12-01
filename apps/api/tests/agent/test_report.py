"""report.py 单测（Day38）：来源去重、非法编号降级、渲染。"""

from app.agent.report import build_source_table, render_markdown, validate_draft
from app.agent.schemas import (
    Finding,
    Observation,
    ReportSource,
    ResearchReport,
    ResearchReportDraft,
)
from app.tools.registry import SourceRef


def _obs(sources):
    return Observation(step_id=1, ok=True, content="x", sources=sources)


def test_build_source_table_dedup():
    o1 = _obs(
        [
            SourceRef(kind="kb", ref="c1", title="t1"),
            SourceRef(kind="kb", ref="c1", title="t1"),
            SourceRef(kind="web", ref="https://a", title=""),
        ]
    )
    o2 = _obs([SourceRef(kind="kb", ref="c1", title="t1")])
    table = build_source_table([o1, o2])
    assert [s.id for s in table] == ["S1", "S2"]


def test_validate_draft_invalid_source_downgrade():
    table = build_source_table(
        [_obs([SourceRef(kind="kb", ref="c1", title="t1")])]
    )
    draft = ResearchReportDraft(
        title="t",
        summary="s",
        findings=[
            Finding(claim="有效结论", sources=["S1"]),
            Finding(claim="无来源结论", sources=["S99"]),
        ],
        conflicts=[],
        open_questions=[],
    )
    r = validate_draft(draft, table)
    assert [f.claim for f in r.findings] == ["有效结论"]
    assert any("无来源结论" in q for q in r.open_questions)
    assert [s.id for s in r.sources] == ["S1"]


def test_validate_draft_bracket_tolerance():
    table = build_source_table(
        [_obs([SourceRef(kind="web", ref="https://a", title="")])]
    )
    draft = ResearchReportDraft(
        title="t",
        summary="s",
        findings=[Finding(claim="c", sources=["[S1]"])],
        conflicts=[],
        open_questions=[],
    )
    r = validate_draft(draft, table)
    assert r.findings[0].sources == ["S1"]


def test_validate_draft_all_findings_downgraded():
    """所有 finding 都无可靠来源时：findings 为空、全部进 open_questions，不报校验错。"""
    draft = ResearchReportDraft(
        title="t",
        summary="信息不足",
        findings=[Finding(claim="无来源结论", sources=["S99"])],
        conflicts=[],
        open_questions=[],
    )
    r = validate_draft(draft, [])
    assert r.findings == []
    assert any("无来源结论" in q for q in r.open_questions)


def test_render_markdown():
    r = ResearchReport(
        title="T",
        summary="结论句",
        findings=[Finding(claim="发现一", sources=["S1"])],
        conflicts=["冲突一"],
        open_questions=["待确认一"],
        sources=[ReportSource(id="S1", kind="kb", ref="c1", title="t1")],
    )
    md = render_markdown(r)
    assert md.startswith("# T")
    assert "发现一" in md and "[S1]" in md
    assert "冲突一" in md and "待确认一" in md
