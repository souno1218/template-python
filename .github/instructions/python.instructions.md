---
applyTo: "**/*.py"
---

<!-- tools/quality/sync_instructions.py が生成する。直接編集せず、AGENTS.md と docs/rules/review/ を直してから生成し直す -->

# レビュー観点 (Python)

共通の観点 (`common.md`) に加えて見る。ruff・ty・pytest で見つかるものは、ここには書かない。

- 型ヒントは、`Any` や広すぎる型 (`dict`・`object`) で逃げていないか。構造のあるデータは `dataclass` や `TypedDict` で表しているか。
- 可変の値 (リスト・辞書) を、引数の既定値やモジュールの変数として共有していないか。
- 例外は、`except Exception:` でまとめて捕まえていないか。捕まえる例外を絞っているか。
- ファイルや接続は `with` で閉じているか。
- パスは `pathlib.Path` で扱い、文字列の連結で作っていないか。
- 標準ライブラリや既存の依存で書けるものに、新しい依存を足していないか。
- テストは `pytest` の書き方 (fixture・parametrize) を使い、同じ形のテストをコピーで増やしていないか。
