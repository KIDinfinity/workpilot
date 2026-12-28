"""校验 eval/datasets/agent_tasks.jsonl 的结构与分布。

用法（仓库根目录）:
    uv run --project apps/api python scripts/validate_agent_tasks.py
    uv run --project apps/api python scripts/validate_agent_tasks.py --dataset eval/datasets/agent_tasks.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FIELDS = [
    "id",
    "task",
    "category",
    "expected_tools",
    "forbidden_tools",
    "must_include_facts",
    "max_steps",
    "requires_approval",
]

CATEGORIES = {"kb_qa", "repo_qa", "research", "breakdown", "multi_tool"}

TOTAL_EXPECTED = 30
PER_CATEGORY = 6


def load_tasks(path: Path) -> list[dict]:
    tasks: list[dict] = []
    with path.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"[行 {lineno}] JSON 解析失败: {exc}")
                sys.exit(1)
            tasks.append(obj)
    return tasks


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 agent_tasks.jsonl")
    parser.add_argument(
        "--dataset",
        default=str(REPO_ROOT / "eval/datasets/agent_tasks.jsonl"),
        help="数据集路径",
    )
    args = parser.parse_args()

    path = Path(args.dataset)
    if not path.exists():
        print(f"数据集不存在: {path}")
        return 1

    tasks = load_tasks(path)
    errors: list[str] = []
    seen_ids: set[str] = set()

    for i, t in enumerate(tasks, start=1):
        tag = f"[{i}] id={t.get('id', '<缺失>')}"

        # 必填字段
        for field in REQUIRED_FIELDS:
            if field not in t:
                errors.append(f"{tag} 缺少字段 {field}")

        # id 唯一且非空
        tid = t.get("id")
        if not isinstance(tid, str) or not tid.strip():
            errors.append(f"{tag} id 为空或非字符串")
        elif tid in seen_ids:
            errors.append(f"{tag} id 重复: {tid}")
        else:
            seen_ids.add(tid)

        # category 合法
        cat = t.get("category")
        if cat not in CATEGORIES:
            errors.append(f"{tag} category 非法: {cat!r}")

        # 工具列表类型与交集
        for key in ("expected_tools", "forbidden_tools", "must_include_facts"):
            val = t.get(key)
            if not isinstance(val, list):
                errors.append(f"{tag} {key} 应为列表，实际 {type(val).__name__}")
                continue

        expected = set(t.get("expected_tools") or [])
        forbidden = set(t.get("forbidden_tools") or [])
        overlap = expected & forbidden
        if overlap:
            errors.append(f"{tag} expected 与 forbidden 交集非空: {sorted(overlap)}")

        # max_steps 为正整数
        ms = t.get("max_steps")
        if not isinstance(ms, int) or ms <= 0:
            errors.append(f"{tag} max_steps 应为正整数，实际 {ms!r}")

        # requires_approval 为布尔
        if not isinstance(t.get("requires_approval"), bool):
            errors.append(f"{tag} requires_approval 应为布尔")

    # 全局约束
    if len(tasks) != TOTAL_EXPECTED:
        errors.append(f"任务总数应为 {TOTAL_EXPECTED}，实际 {len(tasks)}")

    cat_counts = Counter(t.get("category") for t in tasks)
    for cat in CATEGORIES:
        if cat_counts.get(cat, 0) != PER_CATEGORY:
            errors.append(f"category={cat} 应有 {PER_CATEGORY} 条，实际 {cat_counts.get(cat, 0)}")

    approval_count = sum(1 for t in tasks if t.get("requires_approval"))
    fs_count = sum(
        1 for t in tasks if any(x.startswith("ext.fs.") for x in (t.get("expected_tools") or []))
    )

    # 打印分布
    print(f"总计: {len(tasks)} 条")
    print("分类分布:")
    for cat in sorted(CATEGORIES):
        print(f"  {cat}: {cat_counts.get(cat, 0)}")
    print(f"requires_approval=true: {approval_count}")
    print(f"使用 ext.fs.* 的任务: {fs_count}")

    if errors:
        print(f"\n发现 {len(errors)} 个错误:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("\nOK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
