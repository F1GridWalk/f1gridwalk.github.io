# 書き手の手順（rb62）
1. （担当は R1〜R8・S1〜S4）COMMON.md、SPEC.md（自分の担当の節）、lists.txt（頭の目安と自分の行）を読む。元の版は orig_rules.json・orig_people.json。
2. 担当の項目を1つずつ、出典を開いて書く。下書きは work_<担当>/ に。
3. 出力の JSON（tp_／pp_／pn_／v_＋担当.json）と notes_<担当>.md を /home/claude/rb62/ に書く。
4. 出す前に python で自分で確かめる：JSON が読める、id が正しい、body が今より短くない、扱わない語（ランビアーゼ・Lambiase・筆者・衝撃・激写）が0件、使わない出典が0件、足した URL が lens・topics・columns・deep（people.json・rules.json・deep/rules/ を除く）で未使用（COMMON の例外を除く）、see・examples・appears・内部リンクの先が実在。
5. 最後の報告は日本語で10行以内：書いた数、確かめられなかったこと、サイトの他の場所で見つけた誤り。
