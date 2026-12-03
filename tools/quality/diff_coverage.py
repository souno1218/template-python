"""テストを回し、変更した行のカバレッジが基準以上かを確かめる。

基準 (`diff_cover_fail_under`) と比べる branch (`compare_branch`) は、
pyproject.toml の [tool.quality] に書く。比べる branch が無いとき (まだ push していない
ときなど) は、テストだけ回してカバレッジの検査を飛ばす。

使い方:
    python tools/quality/diff_coverage.py               # pre-push フックと CI
    python tools/quality/diff_coverage.py --skip-tests  # coverage.xml が既にあるとき
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from pathlib import Path


def load_settings() -> tuple[str, float]:
    data = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    quality = data.get("tool", {}).get("quality", {})
    return str(quality.get("compare_branch", "origin/main")), float(
        quality.get("diff_cover_fail_under", 90)
    )


def branch_exists(name: str) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", name], capture_output=True, check=False
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-tests", action="store_true", help="テストを回さない")
    args = parser.parse_args(argv)

    if not args.skip_tests:
        tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], check=False)
        if tests.returncode != 0:
            return tests.returncode

    branch, fail_under = load_settings()
    if not branch_exists(branch):
        print(f"[diff-coverage] {branch} が無いので、カバレッジの検査を飛ばす", file=sys.stderr)
        return 0
    command = [
        "diff-cover",
        "coverage.xml",
        f"--compare-branch={branch}",
        f"--fail-under={fail_under:g}",
    ]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
