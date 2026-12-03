"""チャット型の AI (M365 Copilot など) に渡すレビュー依頼文を作る。

依頼文には次をまとめる。
    1. 依頼と返答の形式
    2. レビュー観点 (共通と、変更したファイルの言語のもの)
    3. 用語集とモジュールの地図 (config.toml の context_docs のうち、あるもの)
    4. 差分 (比べる branch から作業中の内容まで)

使い方:
    uv run --no-project python tools/quality/review_prompt.py              # review.md を書く
    uv run --no-project python tools/quality/review_prompt.py --staged     # stage した差分だけ
    uv run --no-project python tools/quality/review_prompt.py --docs-only  # 差分なし (設計の相談)
    uv run --no-project python tools/quality/review_prompt.py --out -      # 標準出力に出す

差分が --max-chars より長いときは、ファイルごとに分けて review-1.md、review-2.md … を書く。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from pathlib import Path

from check import QUALITY_DIR, ROOT, Profile, active_profiles

REQUEST = """\
# レビューの依頼

あなたはこのプロジェクトのコードレビュアーです。「レビュー観点」に沿って「差分」をレビューしてください。

- 観点ごとに、問題のある箇所と直し方を、次の形式の表で返してください。
  | 観点 | ファイル:行 | 問題 | 直し方 |
- 問題の無い観点は「問題なし」と書いてください。
- 差分から確かめられないことを、推測で問題にしないでください。
- 「用語集とモジュールの地図」があれば、それと食い違う名前や、
  既にある部品の作り直しを指摘してください。
- lint・型・テスト・カバレッジ・重複は機械で検査済みです。それ以外の観点に集中してください。
"""

DOCS_ONLY_REQUEST = """\
# 設計の相談の前提

このプロジェクトの規約・レビュー観点・用語集・モジュールの地図です。
これから設計やコードについて相談するので、この前提に沿って答えてください。
"""


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return result.stdout if result.returncode == 0 else ""


def load_config() -> dict[str, object]:
    return tomllib.loads((QUALITY_DIR / "config.toml").read_text(encoding="utf-8"))


def diff_base(branch: str) -> str | None:
    base = git("merge-base", branch, "HEAD").strip()
    return base or None


def changed_paths(diff_args: list[str]) -> list[str]:
    return git("diff", "--name-only", *diff_args).splitlines()


def untracked_diff(path: str) -> str:
    """git に登録していない新しいファイルを、追加の差分の形にする。"""
    try:
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        lines = ["(テキストでないファイル)"]
    added = "".join(f"+{line}\n" for line in lines)
    return f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{added}"


def per_file_diffs(diff_args: list[str], *, untracked: bool) -> list[tuple[str, str]]:
    """(パス, そのファイルの差分) の一覧。untracked なら、登録していないファイルも含める。"""
    diffs = [(path, git("diff", *diff_args, "--", path)) for path in changed_paths(diff_args)]
    if untracked:
        new = git("ls-files", "--others", "--exclude-standard").splitlines()
        diffs += [(path, untracked_diff(path)) for path in new]
    return diffs


def review_docs(profiles: list[Profile], paths: list[str] | None) -> list[Path]:
    """読ませるレビュー観点。paths が None なら有効な言語のものをすべて。"""
    docs = []
    for profile in profiles:
        if not profile.review:
            continue
        used = paths is None or not profile.extensions
        used = used or any(path.endswith(tuple(profile.extensions)) for path in paths or [])
        if used and (ROOT / profile.review).exists():
            docs.append(ROOT / profile.review)
    return docs


def section(title: str, path: Path) -> str:
    return (
        f"## {title}: {path.relative_to(ROOT).as_posix()}\n\n{path.read_text(encoding='utf-8')}\n"
    )


def context_sections(config: dict[str, object], *, with_agents: bool) -> list[str]:
    raw = config.get("context_docs", [])
    names = [str(name) for name in raw] if isinstance(raw, list) else []
    if with_agents:
        names.insert(0, "AGENTS.md")
    return [section("前提", ROOT / name) for name in names if (ROOT / name).exists()]


def split_chunks(diffs: list[tuple[str, str]], max_chars: int) -> list[str]:
    chunks, current = [], ""
    for _, text in diffs:
        block = f"```diff\n{text}```\n"
        if current and len(current) + len(block) > max_chars:
            chunks.append(current)
            current = ""
        current += block
    if current:
        chunks.append(current)
    return chunks or [""]


def build_documents(args: argparse.Namespace) -> list[str]:
    config = load_config()
    profiles = active_profiles()
    if args.docs_only:
        parts = [DOCS_ONLY_REQUEST, *context_sections(config, with_agents=True)]
        parts += [section("レビュー観点", path) for path in review_docs(profiles, None)]
        return ["\n".join(parts)]

    if args.staged:
        diff_args = ["--cached"]
    else:
        base = diff_base(str(config.get("compare_branch", "origin/main")))
        diff_args = [base] if base else ["HEAD"]
    diffs = per_file_diffs(diff_args, untracked=not args.staged)
    if not diffs:
        raise SystemExit("[review-prompt] 差分が無い")
    header = [REQUEST]
    header += [
        section("レビュー観点", path) for path in review_docs(profiles, [p for p, _ in diffs])
    ]
    header += context_sections(config, with_agents=False)
    chunks = split_chunks(diffs, args.max_chars)
    documents = []
    for index, chunk in enumerate(chunks, start=1):
        part = f"（{index} / {len(chunks)}）" if len(chunks) > 1 else ""
        documents.append("\n".join([*header, f"## 差分{part}\n", chunk]))
    return documents


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--staged", action="store_true", help="stage した差分だけを使う")
    parser.add_argument("--docs-only", action="store_true", help="差分を入れない")
    parser.add_argument("--out", default="review.md", help="書き出すファイル。- で標準出力")
    parser.add_argument("--max-chars", type=int, default=60000, help="1 つのファイルの差分の上限")
    args = parser.parse_args(argv)

    documents = build_documents(args)
    if args.out == "-":
        sys.stdout.write("\n\n".join(documents))
        return 0
    out = Path(args.out)
    paths = (
        [out]
        if len(documents) == 1
        else [out.with_name(f"{out.stem}-{i}{out.suffix}") for i in range(1, len(documents) + 1)]
    )
    for path, text in zip(paths, documents, strict=True):
        path.write_text(text, encoding="utf-8")
        print(f"[review-prompt] {path} を書いた ({len(text)} 文字)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
