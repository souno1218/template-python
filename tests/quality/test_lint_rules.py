"""pyproject.toml の ruff の設定が、わざと悪くしたコードを検出することを確かめる。

ルールを外したり設定を壊したりすると、このテストが落ちる。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

TOO_COMPLEX = "def f(x):\n" + "".join(f"    if x == {i}:\n        x += 1\n" for i in range(11))

SAMPLES = {
    "N802": "def BadName():\n    return 1\n",
    "ARG001": "def f(unused):\n    return 1\n",
    "ERA001": "x = 1\n# x = compute(x, 2)\n",
    "C901": TOO_COMPLEX + "    return x\n",
    "PLR0913": "def f(a, b, c, d, e, g):\n    return a + b + c + d + e + g\n",
    "RET505": "def f(x):\n    if x:\n        return 1\n    else:\n        return 2\n",
    "PGH004": "x = 1  # no" + "qa\n",
}


@pytest.mark.parametrize(("code", "source"), SAMPLES.items())
def test_ruff_detects_bad_sample(code: str, source: str) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--output-format=concise",
            "--stdin-filename=src/sample.py",
            "-",
        ],
        cwd=ROOT,
        input=source,
        capture_output=True,
        text=True,
        check=False,
    )
    assert code in result.stdout
