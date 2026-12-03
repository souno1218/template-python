"""検査の入口。言語を見分けて、その言語の検査をまとめて回す。

言語ごとの検査は tools/quality/profiles/*.toml に書く。プロファイルの detect に書いた
ファイルがリポジトリの直下にあれば、その言語の検査が有効になる (detect が空なら常に有効)。

検査には段階がある。後の段階は、前の段階の検査も含む。
    commit: 速い検査 (lint・整形・型・重複など)。pre-commit フックが回す
    push:   遅い検査 (テスト・変更した行のカバレッジ・guard)。pre-push フックと CI が回す
    deep:   さらに遅い検査 (ミューテーションテストなど)。手で回す

使い方:
    uv run --no-project python tools/quality/check.py                 # push までの検査 (既定)
    uv run --no-project python tools/quality/check.py --stage commit  # commit の検査だけ
    uv run --no-project python tools/quality/check.py --fix           # 直せるものは直してから
    uv run --no-project python tools/quality/check.py --list          # 有効な検査の一覧
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

QUALITY_DIR = Path(__file__).resolve().parent
ROOT = QUALITY_DIR.parents[1]
STAGES = ("commit", "push", "deep")
HOOKS = ("pre-commit", "commit-msg", "pre-push")


@dataclass
class Check:
    """1 つの検査。run のコマンドを順に実行し、どれかが失敗したら失敗とする。"""

    profile: str
    name: str
    stage: str
    run: list[str]
    fix: list[str] = field(default_factory=list)
    requires: str | None = None
    when_exists: str | None = None


@dataclass
class Profile:
    """言語ごとの検査の集まり。"""

    name: str
    detect: list[str]
    extensions: list[str]
    review: str | None
    checks: list[Check]

    def is_active(self, root: Path) -> bool:
        return not self.detect or any((root / name).exists() for name in self.detect)


def as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value]
    raise TypeError(f"文字列か文字列の配列を書く: {value!r}")


def load_profile(path: Path) -> Profile:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    name = str(data.get("name", path.stem))
    checks = [
        Check(
            profile=name,
            name=str(item["name"]),
            stage=str(item.get("stage", "commit")),
            run=as_list(item["run"]),
            fix=as_list(item.get("fix")),
            requires=item.get("requires"),
            when_exists=item.get("when_exists"),
        )
        for item in data.get("checks", [])
    ]
    for check in checks:
        if check.stage not in STAGES:
            raise ValueError(f"{path}: {check.name} の stage は {STAGES} のどれか")
    return Profile(
        name=name,
        detect=as_list(data.get("detect")),
        extensions=as_list(data.get("extensions")),
        review=data.get("review"),
        checks=checks,
    )


def active_profiles(root: Path = ROOT) -> list[Profile]:
    """このリポジトリで有効なプロファイル。common が先に来る。"""
    profiles = [load_profile(path) for path in sorted((QUALITY_DIR / "profiles").glob("*.toml"))]
    profiles.sort(key=lambda profile: (bool(profile.detect), profile.name))
    return [profile for profile in profiles if profile.is_active(root)]


def select_checks(profiles: list[Profile], stage: str, *, only_stage: bool) -> list[Check]:
    limit = STAGES.index(stage)
    return [
        check
        for profile in profiles
        for check in profile.checks
        if (
            STAGES.index(check.stage) == limit if only_stage else STAGES.index(check.stage) <= limit
        )
    ]


def command_args(command: str) -> list[str]:
    """コマンドの文字列を引数に分ける。Windows では gradlew を gradlew.bat に読み替える。"""
    args = shlex.split(command)
    if args and args[0] == "./gradlew" and os.name == "nt":
        args[0] = "gradlew.bat"
    found = shutil.which(args[0]) if args else None
    if found:
        args[0] = found
    return args


def skip_reason(check: Check, root: Path) -> str | None:
    if check.when_exists and not (root / check.when_exists).exists():
        return f"{check.when_exists} が無い"
    if check.requires and shutil.which(check.requires) is None:
        return f"{check.requires} が無い。入れれば検査される"
    return None


def run_check(check: Check, root: Path, *, fix: bool) -> bool:
    for command in [*(check.fix if fix else []), *check.run]:
        print(f"[check] {check.profile}/{check.name}: {command}", flush=True)
        if subprocess.run(command_args(command), cwd=root, check=False).returncode != 0:
            return False
    return True


def warn_if_hooks_missing(root: Path) -> None:
    if os.environ.get("CI"):
        return
    result = subprocess.run(
        ["git", "rev-parse", "--git-path", "hooks"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return
    hooks = root / result.stdout.strip()
    missing = [name for name in HOOKS if not (hooks / name).exists()]
    if missing:
        print(
            f"[check] 警告: git のフック ({', '.join(missing)}) が入っていない。"
            " `uvx pre-commit install` で入れる"
            " (Python のプロジェクトでは `uv run pre-commit install`)",
            file=sys.stderr,
        )


def print_list(profiles: list[Profile]) -> None:
    for profile in profiles:
        for check in profile.checks:
            commands = " && ".join(check.run)
            print(f"{check.stage:7} {profile.name}/{check.name}: {commands}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage", choices=STAGES, default="push", help="この段階までを回す")
    parser.add_argument("--only-stage", choices=STAGES, help="この段階の検査だけを回す")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="この名前の検査だけを回す")
    parser.add_argument("--fix", action="store_true", help="直せるものは直してから検査する")
    parser.add_argument("--list", action="store_true", help="有効な検査の一覧を出す")
    args = parser.parse_args(argv)

    profiles = active_profiles()
    if args.list:
        print_list(profiles)
        return 0
    warn_if_hooks_missing(ROOT)
    stage = args.only_stage or args.stage
    checks = select_checks(profiles, stage, only_stage=args.only_stage is not None)
    if args.only:
        checks = [check for check in checks if check.name in args.only]

    failed, skipped = [], []
    for check in checks:
        reason = skip_reason(check, ROOT)
        if reason:
            skipped.append(f"{check.profile}/{check.name} ({reason})")
        elif not run_check(check, ROOT, fix=args.fix):
            failed.append(f"{check.profile}/{check.name}")

    for item in skipped:
        print(f"[check] 飛ばした: {item}", file=sys.stderr)
    if failed:
        print(f"[check] 失敗: {', '.join(failed)}", file=sys.stderr)
        return 1
    print(f"[check] {len(checks) - len(skipped)} 個の検査が通った", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
