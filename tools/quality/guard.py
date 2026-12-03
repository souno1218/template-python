"""検査を弱める変更を、commit の差分から見つけて止める。

見つけるもの:

1. 理由のない抑制コメントの追加。抑制するときは、同じ行に ` -- 理由` を書く
   (例: `import foo  # noqa: F401 -- 再エクスポートのため`)。pytest の skip / xfail は
   `reason=` を書いてもよい。これは Quality-Ack では通さない。
2. 検査の設定の変更 (pyproject.toml の ruff・ty・pytest・coverage の表、
   pre-commit・CI・jscpd の設定、このディレクトリのツールと設定、Java の buildSrc と
   config/ の検査の設定、build.gradle から検査の plugin を外す変更)。pyproject.toml で
   厳しくする方向の変更 (ルールを足す、無視を外す、基準を上げる) は通す。
3. テストの削除 (テストのファイルを消す、テストの関数を減らす)。

2 と 3 は、人間が確認したうえで commit message に `Quality-Ack: <理由>` の行を書けば通る。

使い方:
    python tools/quality/guard.py --commit-msg .git/COMMIT_EDITMSG  # commit-msg フック
    python tools/quality/guard.py --range origin/main..HEAD          # CI。commit ごとに見る
    python tools/quality/guard.py --pre-push                         # pre-push フック
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ACK_RE = re.compile(r"^Quality-Ack:\s*\S", re.MULTILINE)
REASON_RE = re.compile(r"\s--\s+\S|reason\s*=")

SUPPRESSIONS: dict[str, list[re.Pattern[str]]] = {
    ".py": [
        re.compile(r"#\s*noqa\b"),
        re.compile(r"#\s*(type|ty|pyright):\s*ignore"),
        re.compile(r"#\s*pragma:\s*no\s*cover"),
        re.compile(r"pytest\.mark\.(skip|skipif|xfail)\b"),
        re.compile(r"pytest\.(skip|xfail)\("),
    ],
    ".java": [
        re.compile(r"@SuppressWarnings\b"),
        re.compile(r"\bNOSONAR\b"),
        re.compile(r"\bNOPMD\b"),
        re.compile(r"CHECKSTYLE:OFF"),
        re.compile(r"@Disabled\b"),
    ],
}

TEST_DEFS: dict[str, re.Pattern[str]] = {
    ".py": re.compile(r"^\s*(async\s+)?def\s+test_"),
    ".java": re.compile(r"@(Test|ParameterizedTest|RepeatedTest)\b"),
}

TEST_PATHS = ("tests/*", "src/test/*")

# 変更 (修正・削除) に Quality-Ack が要るファイル。新しく足すのは通す
PROTECTED_PATHS = (
    ".pre-commit-config.yaml",
    ".jscpd.json",
    ".gitlab-ci.yml",
    ".github/workflows/*",
    "tools/quality/*",
    "tools/okf/*",
    "buildSrc/*",
    "config/checkstyle/*",
    "config/pmd/*",
)

# この行を消すと検査が外れる、というファイルと行の印
PROTECTED_LINES: dict[str, str] = {
    "build.gradle.kts": "quality-conventions",
    "build.gradle": "quality-conventions",
}

# pyproject.toml の中で見張る表
PROTECTED_TABLES = ("tool.ruff", "tool.ty", "tool.pytest", "tool.coverage")

# 値を足すと厳しくなる配列のキーと、値を外すと厳しくなる配列のキー。キーの最後の要素で判定する
STRICTER_WHEN_ADDED = {"select", "extend-select", "addopts", "include"}
STRICTER_WHEN_REMOVED = {"ignore", "extend-ignore", "exclude", "extend-exclude"}
# 数値を下げると厳しくなる / 上げると厳しくなるキー
STRICTER_WHEN_LOWER = {
    "max-complexity",
    "max-args",
    "max-positional-args",
    "max-branches",
    "max-returns",
    "max-statements",
    "max-locals",
    "max-nested-blocks",
    "max-bool-expr",
    "line-length",
}
STRICTER_WHEN_HIGHER = {"fail_under"}

SELF_PATH = "tools/quality/guard.py"
# 外から取り込んだツール。抑制コメントの書き方が違うので検査しない (変更には Quality-Ack が要る)
VENDORED_PATHS = ("tools/okf/*",)
# 抑制の行に理由が無いとき、続く何行までを見るか (複数行に分けた呼び出しのため)
REASON_LOOKAHEAD = 3
CONFIG = Path(__file__).resolve().parent / "config.toml"


@dataclass
class Findings:
    """見つけた問題。blocking は Quality-Ack でも通さない。"""

    blocking: list[str] = field(default_factory=list)
    needs_ack: list[str] = field(default_factory=list)


@dataclass
class Revision:
    """比べる 2 つの版。new が None なら index (staged) を表す。"""

    old: str | None
    new: str | None

    def diff_args(self) -> list[str]:
        if self.new is None:
            return ["--cached"]
        return [self.old or empty_tree(), self.new]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout


def empty_tree() -> str:
    """空の tree のハッシュ。親の無い commit と比べるときに使う (SHA-1 と SHA-256 で違う)。"""
    return subprocess.run(
        ["git", "hash-object", "-t", "tree", "--stdin"],
        input="",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], capture_output=True, check=False).returncode == 0


def show(ref: str | None, path: str, *, index: bool = False) -> str | None:
    """ある版のファイルの中身。無ければ None。"""
    spec = f":{path}" if index else f"{ref}:{path}"
    if not index and ref is None:
        return None
    result = subprocess.run(
        ["git", "show", spec], capture_output=True, text=True, encoding="utf-8", check=False
    )
    return result.stdout if result.returncode == 0 else None


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def changed_files(rev: Revision) -> list[tuple[str, str]]:
    """(状態, パス) の一覧。状態は A (追加)・M (修正)・D (削除)・R (名前の変更)。"""
    out = git("diff", "--name-status", "-M", *rev.diff_args())
    result = []
    for line in out.splitlines():
        parts = line.split("\t")
        result.append((parts[0][0], parts[-1]))
    return result


def patch_lines(rev: Revision) -> dict[str, tuple[list[str], list[str]]]:
    """ファイルごとの (足した行, 消した行)。"""
    out = git("diff", "-U0", "-M", "--no-color", *rev.diff_args())
    result: dict[str, tuple[list[str], list[str]]] = {}
    current: tuple[list[str], list[str]] = ([], [])
    old_path = ""
    for line in out.splitlines():
        if line.startswith("--- "):
            old_path = line.removeprefix("--- a/")
        elif line.startswith("+++ "):
            new_path = line.removeprefix("+++ b/")
            current = result.setdefault(old_path if new_path == "/dev/null" else new_path, ([], []))
        elif line.startswith("+"):
            current[0].append(line[1:])
        elif line.startswith("-"):
            current[1].append(line[1:])
    return result


def has_reason(added: list[str], index: int, start: int) -> bool:
    """抑制の印より後ろか、続く数行 (複数行に分けた呼び出し) に理由があるか。"""
    if REASON_RE.search(added[index][start:]):
        return True
    following = added[index + 1 : index + 1 + REASON_LOOKAHEAD]
    return added[index].rstrip().endswith("(") and any("reason=" in line for line in following)


def check_suppressions(path: str, added: list[str], findings: Findings) -> None:
    patterns = SUPPRESSIONS.get(Path(path).suffix, [])
    if path == SELF_PATH or matches(path, VENDORED_PATHS) or not patterns:
        return
    for index, line in enumerate(added):
        for pattern in patterns:
            hit = pattern.search(line)
            if hit and not has_reason(added, index, hit.start()):
                findings.blocking.append(
                    f"{path}: 理由のない抑制を足している。"
                    f"同じ行に ` -- 理由` を書く: {line.strip()}"
                )
                break


def check_protected_lines(path: str, removed: list[str], findings: Findings) -> None:
    marker = PROTECTED_LINES.get(path)
    if marker and any(marker in line for line in removed):
        findings.needs_ack.append(f"{path}: 検査の設定 ({marker}) を外している")


def check_tests(path: str, lines: tuple[list[str], list[str]], findings: Findings) -> None:
    pattern = TEST_DEFS.get(Path(path).suffix)
    if pattern is None:
        return
    added = sum(1 for line in lines[0] if pattern.search(line))
    removed = sum(1 for line in lines[1] if pattern.search(line))
    if removed > added:
        findings.needs_ack.append(f"{path}: テストを {removed - added} 個減らしている")


def flatten(table: object, prefix: str = "") -> dict[str, object]:
    if not isinstance(table, dict):
        return {prefix: table}
    flat: dict[str, object] = {}
    for key, value in table.items():
        flat.update(flatten(value, f"{prefix}.{key}" if prefix else str(key)))
    return flat


def protected_settings(text: str | None) -> dict[str, object]:
    if text is None:
        return {}
    data = flatten(tomllib.loads(text))
    return {k: v for k, v in data.items() if k.startswith(PROTECTED_TABLES)}


def is_stricter(key: str, old: object, new: object) -> bool:
    """old から new への変更が、検査を厳しくする方向だけか。"""
    name = key.rsplit(".", 1)[-1]
    if isinstance(old, list) and isinstance(new, list):
        old_items, new_items = set(map(str, old)), set(map(str, new))
        added, removed = new_items - old_items, old_items - new_items
        if name in STRICTER_WHEN_ADDED:
            return not removed
        if name in STRICTER_WHEN_REMOVED or ".per-file-ignores." in key:
            return not added
        return False
    if isinstance(old, int | float) and isinstance(new, int | float):
        if name in STRICTER_WHEN_LOWER:
            return new < old
        if name in STRICTER_WHEN_HIGHER:
            return new > old
    return False


def check_pyproject(old_text: str | None, new_text: str | None, findings: Findings) -> None:
    old, new = protected_settings(old_text), protected_settings(new_text)
    for key in sorted(old.keys() | new.keys()):
        if key not in new:
            findings.needs_ack.append(f"pyproject.toml: {key} を消している")
        elif key not in old:
            if not (key.split(".")[-1] in STRICTER_WHEN_ADDED and isinstance(new[key], list)):
                findings.needs_ack.append(f"pyproject.toml: {key} を足している ({new[key]!r})")
        elif old[key] != new[key] and not is_stricter(key, old[key], new[key]):
            findings.needs_ack.append(
                f"pyproject.toml: {key} を変えている ({old[key]!r} → {new[key]!r})"
            )


def inspect(rev: Revision) -> Findings:
    findings = Findings()
    for path, lines in patch_lines(rev).items():
        check_suppressions(path, lines[0], findings)
        check_protected_lines(path, lines[1], findings)
        check_tests(path, lines, findings)
    for status, path in changed_files(rev):
        if status == "D" and matches(path, TEST_PATHS):
            findings.needs_ack.append(f"{path}: テストのファイルを消している")
        if status in "MD" and matches(path, PROTECTED_PATHS):
            findings.needs_ack.append(f"{path}: 検査の設定やツールを変えている")
        if path == "pyproject.toml" and rev.old is not None:
            new_text = show(None, path, index=True) if rev.new is None else show(rev.new, path)
            check_pyproject(show(rev.old, path), new_text, findings)
    return findings


def report(title: str, findings: Findings, message: str) -> bool:
    """問題を表示し、通せるなら True を返す。"""
    acked = bool(ACK_RE.search(message))
    if not findings.blocking and (acked or not findings.needs_ack):
        return True
    print(f"[guard] {title}", file=sys.stderr)
    for item in findings.blocking:
        print(f"  - {item}", file=sys.stderr)
    if findings.needs_ack and not acked:
        for item in findings.needs_ack:
            print(f"  - {item}", file=sys.stderr)
        print(
            "  検査を弱める変更は、人間が確認してから commit message に"
            " `Quality-Ack: <理由>` の行を書いて commit する。"
            "AI は、人間の承認なしにこの行を書かない。",
            file=sys.stderr,
        )
    return False


def run_commit_msg(message_file: str) -> bool:
    text = Path(message_file).read_text(encoding="utf-8")
    message = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    head = "HEAD" if git_ok("rev-parse", "--verify", "--quiet", "HEAD") else None
    return report("この commit", inspect(Revision(head, None)), message)


def run_range(spec: str) -> bool:
    ok = True
    for commit in git("rev-list", "--reverse", "--no-merges", spec).split():
        parent = f"{commit}^" if git_ok("rev-parse", "--verify", "--quiet", f"{commit}^") else None
        message = git("log", "-1", "--format=%B", commit)
        title = f"commit {commit[:10]} {message.splitlines()[0] if message else ''}"
        ok = report(title, inspect(Revision(parent, commit)), message) and ok
    return ok


def compare_branch() -> str:
    data = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    return str(data.get("compare_branch", "origin/main"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--commit-msg", metavar="FILE", help="commit message のファイル")
    group.add_argument("--range", metavar="A..B", help="この範囲の commit を 1 つずつ見る")
    group.add_argument("--pre-push", action="store_true", help="比べる branch からの範囲を見る")
    args = parser.parse_args(argv)
    if args.commit_msg:
        return 0 if run_commit_msg(args.commit_msg) else 1
    if args.range:
        return 0 if run_range(args.range) else 1
    base = compare_branch()
    if not git_ok("rev-parse", "--verify", "--quiet", base):
        print(f"[guard] {base} が無いので、push 前の検査を飛ばす", file=sys.stderr)
        return 0
    return 0 if run_range(f"{base}..HEAD") else 1


if __name__ == "__main__":
    sys.exit(main())
