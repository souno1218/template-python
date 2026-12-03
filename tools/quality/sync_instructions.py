"""AI ツール向けの指示ファイルを、AGENTS.md とレビュー観点から生成する。

本文は AGENTS.md と docs/rules/review/*.md だけに書き、ツールごとのファイルはここで作る。
    .github/copilot-instructions.md               GitHub Copilot: AGENTS.md への案内と共通の観点
    .github/instructions/<言語>.instructions.md   GitHub Copilot: 言語のファイルだけに効く観点

Claude Code は CLAUDE.md から AGENTS.md を読むので、ここでは作らない。
GitHub Copilot のファイルの形式 (applyTo) は、導入するときに公式の資料で確かめること。

使い方:
    uv run --no-project python tools/quality/sync_instructions.py          # 生成する
    uv run --no-project python tools/quality/sync_instructions.py --check  # 食い違いを検査する
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from check import ROOT, Profile, active_profiles

MARK = (
    "<!-- tools/quality/sync_instructions.py が生成する。直接編集せず、"
    "AGENTS.md と docs/rules/review/ を直してから生成し直す -->\n\n"
)

COPILOT_HEADER = """\
# このリポジトリでの作業

このリポジトリの規約は [AGENTS.md](../AGENTS.md) にある。作業を始める前に読み、従うこと。
変更を終える前に `uv run --no-project python tools/quality/check.py` を実行して通すこと。

"""


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def expected_files(profiles: list[Profile]) -> dict[Path, str]:
    files: dict[Path, str] = {}
    common = next((p for p in profiles if not p.detect and p.review), None)
    body = read(common.review) if common and common.review else ""
    files[ROOT / ".github" / "copilot-instructions.md"] = MARK + COPILOT_HEADER + body
    for profile in profiles:
        if not (profile.detect and profile.extensions and profile.review):
            continue
        apply_to = ",".join(f"**/*{ext}" for ext in profile.extensions)
        front = f'---\napplyTo: "{apply_to}"\n---\n\n'
        path = ROOT / ".github" / "instructions" / f"{profile.name}.instructions.md"
        files[path] = front + MARK + read(profile.review)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="書かずに、食い違いだけを検査する")
    args = parser.parse_args(argv)

    stale = []
    for path, text in expected_files(active_profiles()).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(path.relative_to(ROOT).as_posix())
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"[sync-instructions] {path.relative_to(ROOT).as_posix()} を書いた")
    if stale:
        print(
            f"[sync-instructions] 本文と食い違っている: {', '.join(stale)}。"
            " `uv run --no-project python tools/quality/sync_instructions.py` で生成し直す",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
