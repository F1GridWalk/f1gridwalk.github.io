# OFF GRID コラムの決まり（BRIEF・作り直し版 2026-11-17）
- 形：公開済みの lens/williams-sainz-albon-test-drivers-20261116.json と lens/maffei-f1-sale-20261116.json を開き、同じキー・同じ形の JSON を作る（slug, type "column", series "offgrid", topics, gpLabel, published, big, title, titleHtml, dek, eyeHtml, eyeSub, noteTags, topLead, eye{layout "pillar", label "こぼれ話", h1Html, sub}, body, extraSources）。body の要素の形（['p', ...] や見出しの形）も公開済みのものに合わせる。LENS.md の「OFF GRID」の項も読む。
- 文体：本文は です・ます調（公開済みの OFF GRID と同じ）。題名は30字前後、「」には本人の言葉の訳だけ。titleHtml は題名と同じ文で、強調は <em>。dek は2〜3文。
- 本文：1200〜1500字（URL を除く）。小見出し2〜3、最後に読者への問いかけを1つ。編集部の見方は「編集部としては〜と見ています」。「私」「筆者」「F1 Grid Walkとしては」は使わない。
- 事実：元記事を開き、書いてあることだけを使う。うわさは媒体名と「〜と報じた」。また聞きは元の媒体名を書く。発言の場（いつ・どこ）は出典で確かめられたときだけ書く。順位・点・日程は F1 公式。
- 出典にしない：F1-Gate、topnews.jp、日本のファンブログ・まとめ、Wikipedia、匿名のSNS。
- extraSources：使った元記事を {source, region, lang, title（日本語の題）, url}。地域表記は既存の lens に合わせる（RacingNews365 英語版はイギリス）。
- topics：news/articles.json か articles.json に合う topic があれば、なければ []。
- noteTags：#F1 #F1jp と関係する語、最後に #F1こぼれ話 #OFFGRID。topLead は「〜はサイトで」で終わる1行で、サイトに本当にあることだけ。
- 人名は deep/people.json の表記。平川のメキシコの結果は「13位でチェッカー、ほかの車への罰で繰り上がり、正式結果10位・1点」と書き、「10位でゴール」とは書かない。
- 私生活・家族の話は書かない。「衝撃」「激写」は使わない。作業メモ（未確認、要確認など）を本文に書かない。
- 2026年は全23戦。サンパウロGPが第20戦（11/8）、次は第21戦ラスベガスGP（現地11/19〜21）。

- サイトのニュース要約（/news/<id>/）にリンクするときは、同じ原文が2つの id で入っていないか確かめ、先に入った id（はじめに紹介したページ）を使う。あとの id のページは一覧と検索から外されている（11/20 サイト係）。
- ホンダのF1拠点は「HRC Sakura（栃木県さくら市）」と書く（「さくら」だけにしない）。2021年までの話は「HRD Sakura」。（11/27 オーナー指示）

## 追記（11/29、自動公開のために）
- 使ってはいけない出典（すべて）：F1-Gate、topnews.jp、F1情報通 f1jouhou、f1are、日本のファンブログ・まとめ、Yahoo!ニュースのコメント、Wikipedia、匿名SNS、f1technical.net、F1-Fansite、Formula 1 Dictionary、Pit Debrief、F1 Oversteer、sundayguardianlive、転載・まとめサイト（lomazoma、headtopics、GRANDPRIX247、scuderiafans など）。
- 重なりの決まり：公開済みの lens・topics・deep が出典にした URL と「」は、別の原稿で使わない（リンクはよい）。例外（参照扱いで何本でもよい）は、F1 公式の結果・順位表・日程のページ、FIA の文書・規則・公式発表・会見の書き起こし（各原稿は自分の担当の人の発言だけ）、チーム公式のプレビュー・リリース・発表（同じ「」は不可）。**F1 公式の記事（レポート、What the teams said、解説、NEED TO KNOW など）は例外ではない。一度どこかで使われたら別の原稿では使えない。** deep（ルールブック）の出典との重なりは許される。
- 題名の「」は、本文の引用と一字一句同じ連続した部分。地の文・言い換えを「」に入れない。
- 私生活・家族・健康・資産に触れない。ランビアーゼの欠席は「個人的な事情」とだけ書く。ストロールの背中の痛みはチームの公式の説明があるときだけ。
- 表記：ピレリのシモーネ・ベラは「ベラ」。people.json にない人は autosport web（as-web.jp）の表記。
- 裏方（エンジニアなど）の事実は、公式があれば公式、なければ別々の大手媒体2本以上。1媒体だけなら媒体名をつける。
