# レビュー観点 (Java)

共通の観点 (`common.md`) に加えて見る。Spotless・Checkstyle・PMD・Error Prone・NullAway・JUnit で見つかるものは、ここには書かない。

- 実装が 1 つしかないのに、`FooService` と `FooServiceImpl` のような組を作っていないか (層の境界のインターフェースは除く)。
- 必要のない Factory・Builder・Singleton を作っていないか。引数が少ないならコンストラクタで足りないか。
- 値を持つだけのクラスは `record` で書いているか。getter と setter だけのクラスを作っていないか。
- `Optional` は戻り値だけに使い、フィールドや引数に使っていないか。
- null を返していないか。null を許すところには `@Nullable` を付けているか。
- `catch (Exception e)` で例外をまとめて捕まえていないか。checked 例外を `RuntimeException` で包むときは、理由が分かるか。
- コレクションを返すとき、内部のリストをそのまま外に出していないか (`List.copyOf` などで守っているか)。
- static な可変の状態を持っていないか。
- テストは JUnit 5 の書き方 (`@ParameterizedTest` など) を使い、同じ形のテストをコピーで増やしていないか。
