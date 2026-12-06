# 12/7 朝の自動公開（OFF GRID）— 出典の割り当て

## 共通
- 決まりは OG/BRIEF.md（重なりの決まり・使ってはいけない出典をふくむ）と OG/WRITER.md。
- slug の日付は 20261207。published は "TBD"。gpLabel は「アブダビGP」。series "offgrid"、type "column"。
- 状況：最終戦アブダビGP（第23戦）の決勝は現地12/6。フェルスタッペンが優勝。決勝のあと、ノリスに5秒のタイム加算（ラッセルとの争いでコース外から利益）が出て、レッドブルがコンストラクターズ3位（485点）、マクラーレン4位（484点）になったと報じられている。順位・点・結果は F1 公式の結果・順位表（https://www.formula1.com/en/results/2026/team など）で確かめる。F1 公式のページが古い（加算の前）なら、そのことを書き分ける。
- 公開済みの lens・topics・deep が出典にした URL と「」は使わない（リンクはよい）。とくに 12/7 未明の7本（lens/*-20261207.json：verstappen-wins-abu-dhabi-finale、norris-investigation-one-point、hadjar-pole-to-eighth、russell-third-in-championship、mclaren-team-orders-piastri、haas-holds-seventh、aston-honda-finale-race）、6:50 の WORLD GRID lens/colapinto-worst-start-abudhabi-20261207、STORY の topics/stella-keep-my-feet-on-the-ground・hamilton-i-know-i-can-do-better・hadjar-very-hungry-on-that-couch・verstappen-i-promised-to-win-for-him・lambiase-what-a-beautiful-fairytale・piastri-wish-it-had-ended-two-laps-earlier を必ず開いて、使われた URL と「」を外す。例外（F1 公式の結果・順位表、FIA の文書、チーム公式のリリース）は重なってよいが同じ「」は不可。
- 同じ朝のほかの案（OG/*.json）と URL・「」を重ねない。
- 「〜時点」と書くときは、実際に出典で見た日時だけ。

## 案
- 案1 OFF norris-penalty-mclaren-review-20261207（ノリス「信じられないほど悔しい」　マクラーレンは再審査の請求を検討）
  - 元記事：PlanetF1 https://www.planetf1.com/news/lando-norris-responds-fia-abu-dhabi-gp-penalty （チームの声明でのノリスとステラの言葉。Right of Review を規則の期限内に検討、水曜まで、という記述）。F1 公式 https://www.formula1.com/en/latest/article/norris-handed-post-race-penalty-at-abu-dhabi-gp-as-mclaren-lose-p3-in-constructors-championship.44zdcszmuvGWjc0At8N9SP はこの案だけが使う。FIA の決定文書（ノリスの Car 1 の decision。WebSearch で fia.com の decision-document を探す。開けなければ使わない）。
  - 話：裁定の中身（5秒、理由、軽減の理由はあれば）と、それで変わった順位（F1 公式で確かめる）、チームの声明、再審査（Right of Review）は何か。再審査の仕組みは DEEP #65 https://f1gridwalk.github.io/deep/post-race-investigation-when-final/ にリンクし、条文の細部は deep の書き方（ISC の再審査、96時間）と食い違わないように。期限の「水曜」は出典の言葉として書く（自分で計算した日時を言い切らない）。
  - STORY topics/stella-keep-my-feet-on-the-ground が使った URL（Sky Sports 13620687、RN365、Speedcafe、TSN、PlanetF1 の penalty-options・lambiase 記事）と「」（「それはレースではない」「シンプルに保った」など）は使わない。賞金の額は書かない。lens/norris-investigation-one-point の続報なので、そこへのリンクを入れる。
- 案2 OFF miyata-f2-finale-eighth-20261207（宮田莉朋、F2最終戦のフィーチャーレースは8位）【日本向け】
  - 元記事：Motorsport Week https://www.motorsportweek.com/2026/12/06/f2-2026-abu-dhabi-gp-feature-race-results/ （フィーチャーレース：1位ウゴチュクウ、2位ダン＝王座、宮田8位）。FIA F2 公式（fiaformula2.com）の結果・ドライバーズの最終順位・スプリントの結果、ハイテック公式、autosport web（as-web.jp）の宮田の言葉があれば媒体名つき。F1 公式の F2 記事があれば。
  - 話：アブダビのスプリントとフィーチャーの結果、宮田の最終順位と点（公式で確かめられたものだけ）、王者ダン（people.json の表記。「アレクサンダー・ダン」か確かめる）、2027年は未発表なら「発表はまだない」と出典つきで（言い切りに注意）。lens/miyata-f2-finale-abu-dhabi-20261201 の続き。そこが使った URL と「」（「まだまだ世界で戦いたい」など）は使わない。山越陽悠はアブダビに出ていない（出ていたかは出典で確かめる）。
  - pitdebrief、autoracing1、coffeecornermotorsport、Wikipedia は使わない。
- 案3 OFF hamilton-ferrari-simulation-gap-20261207（ハミルトン、フェラーリのシミュレーションに「〜」　最終戦の週末）
  - 元記事：Formel1.de https://www.formel1.de/news/grand-prix-berichte/2026-12-06/lewis-hamilton-aergert-sich-simulationen-von-ferrari-liegen-meilenweit-daneben （サイトの要約は https://f1gridwalk.github.io/news/de-formel1de-hamilton-ferrari-simulations/ 。同じ原文の id がほかにないか news/archive.json で確かめる）。英語の原文（予選のあとの取材）があれば Motorsport.com・Autosport など大手で照らし、原文から訳す。今季の別の時期のシミュレーターの話（カナダGP前の「使わない」など）は、記事の年（2026年か）を確かめてから、別の媒体の記事で1〜2文だけ。
  - 話：予選のあとの言葉（予測したバランスが外れる、夜に変更を重ねる、ブレーキングポイント、最終コーナーのバッテリー）と、決勝の結果（F1 公式の結果）。STORY topics/hamilton-i-know-i-can-do-better が使った URL・「」は使わない（決勝の順位・点の数字はF1公式で書いてよい）。最終順位（ドライバーズ）は F1 公式の順位表で、加算のあとの版かどうかに注意。
