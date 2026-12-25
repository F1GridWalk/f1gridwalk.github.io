# T5 の確認（12月25日）
9本とも fix/topics__<slug>.v.json を出した。公開可。直したのは antonelli、honda、kato、nakamura、tsuboi の5本。ほかの4本は fix 版と同じ中身。
- antonelli：dek と answer を「前日に」にそろえた。訂正の中身は F1公式2本（クラッシュ8/30・10分・約52G、発表8/31・翌日）と theScore（electrical problem、ラッセルを抜いた直後）で確認。
  - 残る点：元の「中東の2戦が延期と中止になり、次は鈴鹿」も順が逆だった（鈴鹿3/29が先）。文は外してあるが、訂正文では触れていない。
  - 2025年メルボルン4位の F1公式ページは許可外で開けず（URL は F1公式の一覧で確認）。
- beganovic：旧題名の原典（F2公式）は2回の検索で見つからず。新しい題名は本文の引用の連続した一部。slug は同じ。Formula Scout は許可外で開き直せていない（11/20の確認記録が根拠）。旧題名は colidx.json と作成ずみの HTML に残るので、build.py の作り直しが要る。
- hadjar：出典の追加なし。外したあとの文の筋は通る。もとからある出典は開き直していない。
- honda-watanabe-pride：Car Watch とレスポンス（「レースはホンダのDNAですが、環境対応もホンダのDNA」）を確認。outlets の ja-f1are-honda-watanabe-target を外した（5→4件。T8 の扱いにそろえた）。
- kato：10位は Honda公式（7/5 第5戦後 "10th in the Drivers' Standings"）で確認。生年月日は FRECA 公式の選手ページで確認できたので残し、開けない taitokato.com と差し替えた。0.521秒差は Motorsport.com の結果表で確認できたので本文に戻した。as-web 1348833 は原題に直した。山越のグリッドは本文7番、AUTOSPORT web は6番（もとからの食い違い。直していない）。
- nakamura：開けない FIA F3 公式を GB3 公式（FRECA 2025 10位）に差し替え。checkedNote も。
- piastri：F1公式の2025年の順位表は423・421・410で、差は11点。訂正文と合う。7勝・ポール6回・15戦（Crash.net）、表彰台16回（McLaren）、バクー（F1公式）も確認。
- tsuboi：プレマの10位は FIA 公式の順位表（51点、11チーム中10位）と RacingNews365 の最終順位で確認。残し、FIA を出典に足した。
- watanabe：GPFans（"make some progress by the first round"）を確認。
- キーの順・インデントは元と同じ。topics に published のキーはなく、checked は変えていない。使わない出典は0件。
- WebSearch は8回。サイトの組み立ては実行していない。
