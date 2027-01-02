# 真夏の読み違い

語り手があなたの頼みに驚き、戸惑い、恥じらい、不服を示す。舞台は、人類がほとんど滅亡し、海に沈むかどうかも分からない日本の田舎の村。感情が「平坦→戸惑い→恥じらい→不服→不服→恥じらい」と移る、1本21秒の掌編が流れ続けるサイトです。訪問者は何も操作しなくてかまいません。画面のどこかを押すか、「次へ」か右矢印キーで、手動でも次の場面へ進めます。

## 最初に一度だけすること

1. この一式をリポジトリの直下に置き、`main` に入れる（`.github` も含む）。
2. Settings → Pages → Source を「GitHub Actions」にする。
3. Actions の「イラスト生成」を手動実行する。最新シナリオの絵がそろうと公開される。

以後は自動です（日本時間の早朝に始まる設定。GitHubの混み具合で数時間遅れることがある）。

- シナリオは週6本。月・水・金がAnima用、火・木・土がDreamshaper用（`.github/workflows/scenario.yml`）。
- 読み上げは、シナリオができるたびに作る（`.github/workflows/voices.yml`）。1作品6場面で、最後の場面は無言。
- イラストは毎日、モデルごとに最大10枚（`config/settings.json` の `images_per_run`）。
- 1作品に使う絵は13枚（1枚目6、別構図6、表紙1）。モデルごとに週3本で39枚、描けるのは週70枚なので、残りは以前の作品の続きと描き直しに回る。片方を増やすときは、もう片方も合わせて増やす。

## 手元で画面だけ確かめる

    python3 scripts/assemble.py --preview   # 最新シナリオを仮の絵も含めて表示
    python3 -m http.server -d site

仮の絵は公開されません。新しいシナリオに仮の絵を付けるには `pip install pillow` のうえで
`python3 scripts/generate_images.py --model anima --placeholder --count 10` を使います。

## スライドショー動画（mp4）

型を1つ登録すると、6枚のイラスト、声、字幕の付いた縦長（1080×1920）の動画を、GitHub Actionsだけで作ります。サイトの作品とは別の仕組みで、互いに影響しません。

### 型を作る・変える・やめる

1. Issues → New issue →「スライドショーの型」を開き、項目を埋めて送る（スマホでもできる）。
2. 「型を保存しました」と返信が付けば完了。`config/slideshow/templates/issue-番号.json` に保存され、**次回の生成から**使われる。
3. 変えるときはIssueの本文を編集する。使うのをやめるときはIssueを閉じ、戻すときは開き直す。

JSONを直接編集してもよい。ただし、あとでIssueを編集すると、Issueの内容で上書きされる。公開リポジトリなので、持ち主と共同編集者以外のIssueは無視する。

### 動画を作る

- **自動**: 毎日0:20（日本時間）ごろ。月30本を日割りにし、足りない分だけを作る（1日3本まで）。失敗した分は翌日以降に取り戻す。有効な型を順に使う。
- **手動**: Actions →「スライドショー動画生成」→ Run workflow。本数（最大12）、型のID、BGMを選べる。月30本には数えない。
- できた動画は、Releasesの「スライドショー 年-月」に、シナリオのJSON（viewer側の台詞も記録）と一緒に入る。

### 決まりごと

- シナリオは、対象物を出す6枚目から1枚目へ逆にたどって筋を作り、そのあと1枚目から読み直して仕上げる（`scripts/slideshow/scenario.py`）。
- 2枚目以降は必ず1枚目を参照する（SnapRef）。6枚目は、1〜5枚目でいちばん大きく描かれた対象物を切り出し、それを下絵と手本にして描き込む（`scripts/slideshow/images.py`）。
- 絵はGemmaが1枚ずつ見て、人数、顔、年齢、服装を確かめる。だめなら3回まで描き直す。使うAIは、Gemma、Anima（SnapRefを含む）、K2-3481だけ。
- 背景は決まった1色にそろえる（`config/slideshow/settings.json` の `background`）。
- 声が終わって0.45秒後に次へ進む。無言の枚は2.2秒。台詞の字数は、全体が20秒前後になるように決まる。
- 声のスタイルはNeutralだけなので、感情は話速、抑揚、補助文で付ける（`config/slideshow/emotions.json`）。感情と意図を増やすときは、Issueフォームの選択肢にも足す。
- BGMは `config/slideshow/bgm/` に置く。声の間は自動で小さくなる。「なし」で無音。
- 7〜9枚目を足すときは、型のJSONの `slides` に追加する（最大9枚。対象物は6枚目のまま）。フォームに「7枚目の感情」「7枚目の意図」を足せば、フォームからも使える。
- **制限は `config/slideshow/restrictions.json` の1ファイルにまとめてある**（年齢の範囲、使えない言葉、対象物にできる体の部位、シナリオへの指示、絵の検査）。型では外せない。性的な内容と20歳未満に見える人物は作らず、「生徒」は大人の受講生として描く。部位を増減したときは、Issueフォームの説明文も直す。

## 決まりごと

- 1シナリオは6ステップ、1ステップ3.5秒。台詞は1〜5ステップに各2文、6ステップは無言の接写シーン。2文で30字以内、1文18字以内（`config/settings.json`）。
- 2文とも、語り手が相手の要求を受けて返す台詞だけにする。相手の台詞や行動は作らず、絵にも相手を出さない（`scripts/generate_scenario.py` の `SYSTEM`）。
- 世界設定は1つに固定（`config/settings.json` の `world`）。海に沈むかどうかは明かさない。場所と題材は `config/themes.json` の8種から乱数で選び、直近の作品と同じ題材は避ける。
- 題材ごとに決めてあるのは、もとの気持ち、あふれ方、終わりの気持ちの3つ（`config/themes.json`）。モデルは台詞だけを書く。`scene` と `item_tags` は台詞には使わず、`item_tags` は絵にだけ使う。
- 登場人物は成人女性のメイド。黒いメイド服、白いエプロン、白いフリルのヘッドドレスを着る（`config/character_parts.json`）。メイドは上から、執事は下からのカメラで描く（`config/image_prompts.json` の `character_roles`）。
- 1人のキャラクターは、AnimaかDreamshaperのどちらか一方だけで描く。
- Animaの2枚目以降は、その作品の1枚目を手本に渡し、顔、髪、服を揃える（SnapRef）。Dreamshaperは、絵の全体を渡すとポーズまで同じになるので、1枚目の顔だけを切り抜いて弱めに渡し、描いたあとに頭の部分だけを1枚目に合わせて描き直す（`scripts/dreamshaper.py`、強さは `face_redraw`）。
- 揃える優先順位は、瞳と顔、髪型、服の順。描くたびに1枚目と同じ人物に見えるかを数値で確かめ、ずれが `max_person_gap` を超えたら描き直す（`scripts/faces.py`）。
- Dreamshaperは「adult」だけでは子どもに見えるので、年齢と輪郭の言葉に置き換えて指示する（`look_words`）。前の画風で描き始めた作品には、置き換えも頭の描き直しも使わない。
- 構図と場面ごとのポーズは役に合わせて指定する。役別指定がない場合は俯瞰とし、ポーズは `config/poses.json` から選ぶ。最終場面は、頼まれた部位や服だけを写す接写にする（`config/closeups.json`)5場面目では、寝転ぶ、うつ伏せ、深く伏せるポーズを使わない（`config/image_prompts.json` の `step_skip_poses`）。
- 1つの作品の中で、同じポーズや似た構図の絵は使わない（`config/image_prompts.json` の `max_similarity`）。すでにある似た絵も、毎日の実行で少しずつ描き直す。
- Dreamshaperは浴衣や甚平だと床や敷物まで描くので、洋服だけにする。Animaも、絵ごとに別の服になる甚平は使わない（`avoid_outfits`）。
- 画風は `config/image_prompts.json` で決める。Animaは座りポーズだけ、Dreamshaperは全部を「案1」（手描き風の細い線、筆の塗り、落ち着いた色、暖かい光）で描く。前の画風で描き始めたDreamshaperの作品は、最後まで前の画風で描く。
- 絵は、人物を画面いっぱいに広げ、中央より少し下に置く（`site/player.js` の `LOWER`）。粗く見えないよう、元の画像の大きさ（Anima 768px、Dreamshaper 512px）より大きくはしない。画素数の多い絵に替えれば、上限も自動で上がる。
- 台詞は四隅のどこかに置き、人物の絵とは絶対に重ねない。重ならない置き方のうち、絵と字がなるべく大きいものを自動で選ぶ。同じくらいなら右上、左上、右下、左下の順。人物のある所は、画面を開いたときに絵から調べる（`site/player.js` の `plan`）。
- 感情の流れは「平坦→戸惑い→恥じらい→不服→不服→恥じらい」に統一する。6場面目は無言で、台詞・音声を付けない。`config/closeups.json` にある題材では、2場面目で頼まれた内容を聞き返し、3場面目で断り、5場面目で受け入れる順番を必ず守る。外れた台詞は書き直させる（`scripts/generate_scenario.py` の `validate_order`）。
- 今回の整理では旧シナリオと関連画像・音声を削除し、現行の1作品だけを残している。
- 読み上げはStyle-Bert-VITS2で、`uezo/maid-k2-3481-multilingual` の声を使う。モデルの音声スタイルはNeutralのみなので、感情の違いは話速・抑揚の設定で近似する（`config/voices.json`）。
- 読み上げは文字起こしと台詞を比べ、読み違いが `max_misread` を超えたら最大4回まで読み直す。台詞を書き直した場面は、次の実行で読み直す。
- 声を出しているときは、読み終わって0.7秒後に次の場面へ進む。声を消しているときと、声がまだない場面は3.5秒のまま。
- ブラウザは、画面が一度押されるまで音を出させない。それまでは無音で流れ、最初に画面を押すとその場面から読み始める。「声を消す」で止められ、次に来たときも覚えている。
- 作品は乱数の順で流す。全作品を一巡するまで同じ作品は出ない。
- 背景は人物を切り抜いて淡い単色に載せる。
- 全場面（6枚。以前の作品は10枚）の1枚目の絵がそろったシナリオだけが公開される。その後の同じ枚数は別構図、最後の1枚は表紙（いまは保存のみ）。

## モデルとライセンス

| 用途 | モデル | ライセンス |
| --- | --- | --- |
| シナリオ | Gemma 4 12B（QAT 4bit） | Apache 2.0 |
| イラスト | Anima Turbo v1.1（Q4、[anima-cpu](https://github.com/sepiablue-ai/anima-cpu)で実行） | CircleStone Labs 非商用（生成画像は対象外） |
| イラスト（1枚目の参照） | SnapRef v3 | CircleStone Labs 非商用 |
| イラスト | LCM Dreamshaper v7 | MIT |
| イラスト（1枚目の参照） | IP-Adapter Plus（SD1.5） | Apache 2.0 |
| 読み上げモデル | [AI Maid K2-3481 Multilingual](https://huggingface.co/uezo/maid-k2-3481-multilingual) | Apache 2.0 |
| 読み上げランタイム | [Style-Bert-VITS2 2.7.0](https://github.com/litagin02/Style-Bert-VITS2) | AGPL-3.0 |
| 読み違いの確認 | Whisper small | MIT |
| 顔の検出 | deepghs/anime_face_detection | MIT |
| 同じ人物かの判定 | CCIP（deepghs/ccip_onnx） | OpenRAIL |
