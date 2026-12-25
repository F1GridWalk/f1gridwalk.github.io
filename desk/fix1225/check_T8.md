# T8 の確認（12月25日）
8本とも fix/topics__<slug>.v.json を出した。公開可。直したのは leclerc、bortoleto、tsunoda の3本。ほかの5本は fix 版と同じ中身。

- leclerc：People（AOL）を出典・checkedNote・sourceItems から外し、「54歳」を本文と common から外した。「兄の親しい友人」は Speedcafe（2025/7/18、"a close friend of Leclerc's older brother"）で確認し、残した。「4日後」は、父にうそを伝えた4日後とも読めた。RacingNews365 では、うそは死去の2日前、バクーの優勝は死去の4日後なので「父が亡くなった4日後」とした（common も）。
- bortoleto：outlets から ja-f1data-baku-stewards-verdict を外した（4→3件）。
- tsunoda：outlets から ja-f1jouhou2-tsunoda-cadillac-contact、ja-f1are-tsunoda-sepang-face を外した（5→3件）。デスクの判断(3)に合わせ、元からあった「3戦だった」「角田がレーシングブルズで3戦」と、ハジャーのけがの記述（本文、common、checkedNote、next の問い）を外した。本人の引用「特にこの3戦のあとは」は残した。sourceItems と出典の note の引用を、本文の引用の形にそろえた。
- outlets の使われ方：build.py は件数が0でも動く形（shown が空なら欄を出さない）。公開済みの topics に0件が17本、1件が21本、2件が27本ある。外したニュースのページから、この STORY への案内は出なくなる。サイトの組み立ては実行していない。
- 出典の照合：F1公式（ブラジルとイタリアの What the teams said、ボルトレートの選手紹介・2025年・2026年・サンパウロ・バクーの裁定、2026年の日程、ノリスの各戦）、FIA の得点表（第17戦までを足し直して339点と332点）、AUTOSPORT web 1382416、GPblog、RacingNews365、Autosport、Speedcafe。どれも支える文と合う。
- JSON のキー・順・インデント・updates は元と同じ。使わない出典の名前と URL は0件。訂正文はなし（事実の誤りの直しではないため）。
- WebSearch は1回。
