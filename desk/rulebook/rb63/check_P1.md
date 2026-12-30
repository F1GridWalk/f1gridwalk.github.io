公開可
# check_P1（2026-12-30）
出力は pp_P1.v.json（7人：担当6人＋matteo-togninalli）。

## 直したところ
- pierre-wache・ben-hodgkinson：「伝えられた」→ Crash.net が「レッドブルが発表した」と伝えた形に。年数はチームが公表していないこと、「2020年代の終わりまで」は媒体の見立てであることを本文に明記（原文 "No contract lengths were officially confirmed by Red Bull"）。
- francesco-marino：新しい代表を「発表する予定」→「探す作業は2027年シーズンの前に終える見通し」（原文 "set to complete the search … ahead of the 2027 campaign"）。出典の題も同じく。
- tom-briggs：「1つしかないデータセンターだけは」→ 車も1つしかないと原文にあるため書き替え。
- gary-gannon：「順位を5つ上げて6位」→ 原文は "about to gain five spots and break into the points"、結果が6位。2つを分けた。「辛抱強い」は原文になく削除（"soothing tones"、"calm"）。
- eddie-irvine：
  - 日本のF3000 の年間2位を1992年→1993年に。元の people.json も1992年（ピレリ）だったが、Sky Sports（4勝で2位）と 8W/FORIX（星野一義と32点で並び勝ち数の差）が1993年で一致。8W を出典に追加。
  - 「1999年に」後ろにとどまった → Motorsport.com の分は元の「フェラーリ時代に」に戻し、マニクールの話は F1公式の分として分けた。
  - ジャガーR3 に「大きく手を入れる前の」を補った（原文 "before we changed everything"）。

## 照らして問題のなかったところ
- アーバインの1999年：各戦の得点の合計は最終戦前70点対66点、最終74点対76点。4勝の大会も F1公式と一致。
- アーバインの12月の取材：車・チーム・走りの話だけ。シューマッハーのけが、セナとのもめごと、私生活、人への悪口はない。
- 消された正しい事実はなし。内部リンクと appears_add の先は実在。足した記事の出典は lens・topics・columns・deep で未使用（F1公式の順位表は例外）。ランビアーゼの名前なし。

## matteo-togninalli（追加のパッチ）
- F1公式 2026-12-18 "has ended his collaboration with Ferrari" で退任を確認（RACER 12/18 も同じ。RACER は lens で使用済みのため出典に入れていない）。
- role・org・short・avoid・seo と、本文の最初の段落・退任の見出し・最後の段落だけを直した。理由・後任は F1公式の記事にないと書いた。ハミルトンとの食い違いの話は書いていない。
- appears に足した退団のコラムには、その臆測に触れた段落がある（リンクだけ。不要ならリンクと appears を外す）。

## 確かめられなかったこと
- レッドブル公式の発表ページ。Motorsport.com のアーバインの記事（開けず。元の文を残した）。Sky Italia の6月6日の版（12/18 の版に替わった。元の項目の記述による）。
- F1公式の 2026/team は開けず、ESPN の順位表で点数を照合（736・545・485・484・7 で一致）。
- 既存のままの段落は、上の直しにかかわる所のほかは出典を開き直していない。
- 字数・段落は目安（1500〜2400字・12〜18段落）に届かない人がいる：マリーノ、ブリッグスは資料が少なく字数も不足、ギャノンは段落数が不足。のばしていない。
