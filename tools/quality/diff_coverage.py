"""変更した行のカバレッジが基準以上かを確かめる。

テストは先に回して、カバレッジのレポート (Cobertura か JaCoCo の XML) を作っておく。
基準 (`diff_cover_fail_under`) と比べる branch (`compare_branch`) は、tools/quality/config.toml
に書く。比べる branch が無いとき (まだ push していないときなど) は、検査を飛ばす。

diff-cover が要るので、次のように呼ぶ (check.py のプロファイルがこの形で呼ぶ)。
    uv run --no-project --with diff-cover==11.0.5 python tools/quality/diff_coverage.py \\
        --report coverage.xml
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.toml"


def load_settings() -> tuple[str, float]:
    data = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    return str(data.get("compare_branch", "origin/main")), float(
        data.get("diff_cover_fail_under", 90)
    )


def branch_exists(name: str) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", name], capture_output=True, check=False
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", required=True, help="カバレッジのレポート (XML)")
    args = parser.parse_args(argv)

    branch, fail_under = load_settings()
    if not branch_exists(branch):
        print(f"[diff-coverage] {branch} が無いので、カバレッジの検査を飛ばす", file=sys.stderr)
        return 0
    if not Path(args.report).exists():
        print(f"[diff-coverage] {args.report} が無い。先にテストを回す", file=sys.stderr)
        return 1
    command = [
        sys.executable,
        "-m",
        "diff_cover.diff_cover_tool",
        args.report,
        f"--compare-branch={branch}",
        f"--fail-under={fail_under:g}",
    ]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
