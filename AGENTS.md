# プロジェクトの規約

AI エージェント（Claude Code、Codex など）向けの規約。本文はこのファイルだけに書く（Claude Code は `CLAUDE.md` からこのファイルを読み込む）。

## 開発環境

- Python は uv で管理する（`uv sync`）。lint と整形は ruff、型検査は ty、テストは pytest。
- 最初にプロジェクト名を書き換える。書き換える場所は README の「テンプレートから作るとき」にある（`pyproject.toml` の `name` と `packages`、`src/project_name/`、`tests/` の import、README の題）。

## 検査

検査はすべて `tools/quality/check.py` が回す。言語は、リポジトリの直下のファイル（`pyproject.toml`・`build.gradle.kts` など）から自動で見分ける。言語ごとの検査は `tools/quality/profiles/*.toml` にある。

- 変更を終える前に、次を実行して通すこと（pre-commit・pre-push・CI でも同じものが動く）。
  ```bash
  uv run --no-project python tools/quality/check.py          # push までの検査
  uv run --no-project python tools/quality/check.py --fix    # 整形などを直してから検査する
  ```
- コードを書く前に、レビュー観点（`docs/rules/review/common.md` と、言語のもの）を読み、それに沿って書く。
- 新しい関数やクラスを書く前に、同じ働きのものが既にないかを検索で確かめる。

## 検査を弱めない

検査に通らないときは、コードを直す。検査のほうを弱めない。`tools/quality/guard.py` が commit ごとに次を見つけて止める。

- **抑制コメントには理由を書く。** `# noqa`・`# ty: ignore`・`@SuppressWarnings`・`// NOPMD` などは、ルールを指定し、同じ行に ` -- 理由` を書く（例: `import foo  # noqa: F401 -- 再エクスポートのため`、`@SuppressWarnings("unchecked") // -- 外部 API の型のため`）。テストを飛ばすときは `reason=` か ` -- 理由` を書く。理由のない抑制は、どうしても通らない。
- **検査の設定を弱めない・テストを減らさない。** 次の変更には、commit message に `Quality-Ack: <理由>` の行が要る。
  - `tools/quality/`・`tools/okf/`・`.pre-commit-config.yaml`・CI・`.jscpd.json` の修正や削除
  - Python: `pyproject.toml` の ruff・ty・pytest・coverage の設定を弱める変更
  - Java: `buildSrc/`・`config/checkstyle/`・`config/pmd/` の修正、`build.gradle.kts` から `quality-conventions` を外す変更
  - テストのファイルの削除や、テストを減らす変更
- **AI は `Quality-Ack` を自分で書かない。** 必要なときは、どの変更がなぜ必要かを説明して、人間に commit してもらうか、その commit について明示的な許可をもらう。Proposal の承認は、個々の `Quality-Ack` の許可にはならない。
- **`--no-verify` でフックを飛ばさない。** CI が動かない環境では、フックが最後の砦になる。

## AI ツールごとの使い方

- **Claude Code・Codex**: このファイル（AGENTS.md）を読む。
- **GitHub Copilot**: `.github/copilot-instructions.md` と `.github/instructions/*.instructions.md` を読む。これらは `tools/quality/sync_instructions.py` が AGENTS.md とレビュー観点から生成するので、直接編集しない。
- **チャット型の AI（M365 Copilot など）**: リポジトリを読めないので、`uv run --no-project python tools/quality/review_prompt.py` が書き出す `review.md` を渡してレビューを頼む。設計の相談には `--docs-only` で前提だけを書き出して渡す。

## 知識ドキュメントは OKF で書く

このプロジェクトの知識ドキュメントは `.okf/` の Open Knowledge Format (OKF) v0.3 バンドルに置く。検討や実装を始める前に、必ず次を読むこと。

1. `.okf/index.md` と、関係する種別の `index.md`
2. 関係する Decision（過去の判断と理由）

### type の標準（これ以外を使うときは理由を Decision に残す）

| type | 置き場所 | 内容 |
|---|---|---|
| Proposal | `.okf/proposals/` | 施策の開始前に人間が承認する提案書 |
| Decision | `.okf/decisions/` | 採用・不採用などの判断と理由 |
| Experiment | `.okf/experiments/` | 実験の設定・結果・考察 |
| Architecture | `.okf/architecture/` | 構成・設計・モデル構造の説明 |
| Reference | `.okf/references/` | 外部資料・論文・仕様の参照メモ |

### 書き方

- 1ファイル1コンセプト。frontmatter に非空の `type` を必ず書く。雛形は `tools/okf/templates/` にある。
- `generated: { by: "<tool>/<model>", at: "<UTC の日時>" }` を自分の名義で書く（例: `claude/<model>`、`codex/<model>`）。意味が変わらない整形では更新しない。
- 出典のない事実は書かない。`sources` に出典を書き、主張には脚注（ラベルは `sources[].id`）を付ける。
- `verified` は、人間が確認して自分の id（`human:<id>`）を明示したときだけ追記する。推測で付けない。
- 既存ファイルを更新するときは、他者が書いたキー・`verified` 履歴・本文を保つ。
- パス系フィールド（`resource` など）は先頭 `/` で書く。本文のリンクはファイルからの相対パスで書く。
- 変更したら、そのディレクトリの `index.md` と `.okf/log.md`（日付の新しい順）を更新する。
- 終わる前に `python3 tools/okf/validate.py .okf --strict` を実行し、エラーと警告を直す。

### 人間の承認

- Proposal は人間の承認を得てから実行に移す。承認後に Decision を書く。
- 勝手に既存ドキュメントを書き換えない。書き直しは提案して承認を得てから行う。
