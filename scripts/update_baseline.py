"""显式更新评测基线（Day51）。

只在有完整评测报告支撑、且指标确实变好（或有记录在案的有意取舍）时才运行。
用法（仓库根目录）:
    uv run --project apps/api python scripts/update_baseline.py --from eval/reports/latest

约定（与 Makefile eval-full / eval-smoke 输出一致）：
- rag full  → eval/reports/latest/rag.full.json（扁平 metrics）
- rag smoke → eval/reports/latest/rag.smoke.json
- agent full  → eval/reports/latest/agent.full.summary.json（metrics 嵌套在 "summary" 键）
- agent smoke → eval/reports/latest/agent.smoke.json
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def load_metrics(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("summary", data) if isinstance(data, dict) else {}


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return "-"


def update(kind: str, src_dir: Path) -> int:
    baseline = REPO_ROOT / f"eval/baseline/{kind}.json"
    if not baseline.exists():
        print(f"基线不存在（先手工创建）: {baseline}")
        return 2
    data = json.loads(baseline.read_text(encoding="utf-8"))

    full_path = src_dir / f"{kind}.full.json" if kind == "rag" else src_dir / "agent.full.summary.json"
    smoke_path = src_dir / f"{kind}.smoke.json"

    changed = 0
    if full_path.exists():
        data["full"] = {**data.get("full", {}), **load_metrics(full_path)}
        changed += 1
    if smoke_path.exists():
        data["smoke"] = {**data.get("smoke", {}), **load_metrics(smoke_path)}
        changed += 1

    data["dataset_commit"] = git_sha()
    baseline.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"更新 {baseline}（full={full_path.exists()} smoke={smoke_path.exists()}）")
    return 0 if changed else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="显式更新评测基线")
    ap.add_argument("--from", dest="src", required=True, help="latest 目录，如 eval/reports/latest")
    a = ap.parse_args()
    src = Path(a.src)
    rc = 0
    for kind in ("rag", "agent"):
        rc |= update(kind, src)
    return rc


if __name__ == "__main__":
    sys.exit(main())
