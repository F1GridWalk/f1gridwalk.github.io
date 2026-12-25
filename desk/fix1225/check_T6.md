# 確認 T6（9本とも公開可）
- iwasa：題名を「順位やタイムは、あまり気にしない」に。本文の引用に読点を入れ、題名・dek・hook・見出し・引用の表記を同じにした。見出し3は本文の引用の連続した一部に。next の「エアロレイクとは？」→「フリー走行とは？」、terms の aero-rake を外した。titleHtml のキーは topics にはない。motorsport.com 日本版は開けないので、Autosport の FP1 の記事（ミディアムで1分19秒113を確認）に替えた。
- hadjar：モナコ3位は F1公式の結果で確認。元の記事にあった欠場・けがの記述を外した。hook の「22歳は」→「ハジャーは」（年齢の根拠を外したため）。
- antonelli：380点は F1公式の最終442点から、その後4戦の10・12・25・15点を引いて一致（フェルスタッペン261点も341−80で一致。Crash.net も380と261）。ランキングのページは今は442点なので、注記を直した。outlets の F1のアレを外した。
- tsunoda：outlets の F1のアレを外した。出走数（3レース・3戦）を dek・common・decision・answer・見出し・本文から外した。引用「この3戦で、このマシンで走りたい…」は「この3戦で」を入れずに分けた。
- bono・kato・newey・piastri・yamakoshi：直しなし。kato（carview）、newey（Motor.es）、piastri（GPblog、SEN）、yamakoshi（F1公式）は差し替えた出典を開いて確認。
- 共通：キーの並び・字下げ・末尾の改行・published は元と同じ。使わない出典は0件。リポジトリの写しで build.py は正常終了。
# 確かめられなかったもの
- AUTOSPORT web の岩佐の記事（1368422）は見出しと冒頭だけ。日本語の引用3つの全文は未確認（趣旨は F1公式の英語と合う）。山越の20歳の根拠（as-web 1379650）は開けない。
# 気づいたこと（直していない）
- iwasa-not-goodbye-to-the-rb22-yet の next「メキシコの『エアロレイクなしで』とは？」と、iwasa-just-think-about-winning の checkedNote に旧題名が残る。colidx.json は作り直しで変わる。
- antonelli の本文はボノを「ハミルトンの7つのタイトルを隣で支えた」とするが、bono の記事は7つのうち6つ。
- tsunoda の記事には、ハジャーの手首のけがの記述が元のまま残る（指示は hadjar の記事だけ）。
