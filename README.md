# 真夏の読み違い

語り手があなたの沈黙を深読みし、驚き、暴走し、後悔し、謝る。舞台は、人類がほとんど滅亡し、海に沈むかどうかも分からない日本の田舎の村。普段の言葉で語る、1本35秒の掌編が流れ続けるサイトです。訪問者は何も操作しなくてかまいません。画面のどこかを押すか、「次へ」か右矢印キーで、手動でも次の場面へ進めます。

## 最初に一度だけすること

1. この一式をリポジトリの直下に置き、`main` に入れる（`.github` も含む）。
2. Settings → Pages → Source を「GitHub Actions」にする。
3. Actions の「イラスト生成」を手動実行する。見本2本の仮の絵が本物に置き換わり、10枚がそろうと公開される。

以後は自動です（日本時間の早朝に始まる設定。GitHubの混み具合で数時間遅れることがある）。

- シナリオは週6本。月・水・金がAnima用、火・木・土がDreamshaper用（`.github/workflows/scenario.yml`）。
- 読み上げは、シナリオができるたびに作る（`.github/workflows/voices.yml`）。1作品10場面で、GitHubのCPUなら15分ほど。
- イラストは毎日、モデルごとに最大10枚（`config/settings.json` の `images_per_run`）。
- 1作品に使う絵は21枚（1枚目10、別構図10、表紙1）。モデルごとに週3本で63枚、描けるのは週70枚なので、残りは描き直しに回る。片方を増やすときは、もう片方も合わせて増やす。

## 手元で画面だけ確かめる

    python3 scripts/assemble.py --preview   # 見本2本を仮の絵で見る
    python3 -m http.server -d site

仮の絵は公開されません。新しいシナリオに仮の絵を付けるには `pip install pillow` のうえで
`python3 scripts/generate_images.py --model anima --placeholder --count 10` を使います。

## 決まりごと

- 1シナリオ＝10ステップ×2文＝35秒（1ステップ3.5秒）。2文で30字以内、1文18字以内（`config/settings.json`）。
- 以前の3文の作品は、1文目と3文目だけを画面に出す（`scripts/assemble.py`）。
- 2文とも、語り手の気持ちを言う台詞だけにする（データでは「」で囲み、画面では外す）。物、場所、天気、ほかの人の名前は出さず、出来事や理由の説明もしない。くだけた俗っぽい話し言葉で書き、冗談にはしない。結末は取り返しのつかない、深刻なものにする（`scripts/generate_scenario.py` の `SYSTEM` と `CONCRETE`）。
- 世界設定は1つに固定（`config/settings.json` の `world`）。海に沈むかどうかは明かさない。場所と題材は `config/themes.json` の8種から乱数で選び、直近の作品と同じ題材は避ける。
- 題材ごとに決めてあるのは、もとの気持ち、あふれ方、終わりの気持ちの3つ（`config/themes.json`）。モデルは台詞だけを書く。`scene` と `item_tags` は台詞には使わず、`item_tags` は絵にだけ使う。
- 登場人物は大人の女性だけにする（`config/character_parts.json` の `person`）。設定に無い人物の作品は、次の生成のときに、台詞を残して新しい人物で描き直す。
- 1人のキャラクターは、AnimaかDreamshaperのどちらか一方だけで描く。
- Animaの2枚目以降は、その作品の1枚目を手本に渡し、顔、髪、服を揃える（SnapRef）。Dreamshaperは、絵の全体を渡すとポーズまで同じになるので、1枚目の顔だけを切り抜いて弱めに渡し、描いたあとに頭の部分だけを1枚目に合わせて描き直す（`scripts/dreamshaper.py`、強さは `face_redraw`）。
- 揃える優先順位は、瞳と顔、髪型、服の順。描くたびに1枚目と同じ人物に見えるかを数値で確かめ、ずれが `max_person_gap` を超えたら描き直す（`scripts/faces.py`）。
- Dreamshaperは「adult」だけでは子どもに見えるので、年齢と輪郭の言葉に置き換えて指示する（`look_words`）。前の画風で描き始めた作品には、置き換えも頭の描き直しも使わない。
- 構図は常に俯瞰。ポーズは `config/poses.json` の30種から乱数で選ぶ。Dreamshaperは寝転ぶ4種を除く26種。
- 1つの作品の中で、同じポーズや似た構図の絵は使わない（`config/image_prompts.json` の `max_similarity`）。すでにある似た絵も、毎日の実行で少しずつ描き直す。
- Dreamshaperは浴衣や甚平だと床や敷物まで描くので、洋服だけにする。Animaも、絵ごとに別の服になる甚平は使わない（`avoid_outfits`）。
- 画風は `config/image_prompts.json` で決める。Animaは座りポーズだけ、Dreamshaperは全部を「案1」（手描き風の細い線、筆の塗り、落ち着いた色、暖かい光）で描く。前の画風で描き始めたDreamshaperの作品は、最後まで前の画風で描く。
- 絵は、人物を画面いっぱいに広げ、中央より少し下に置く（`site/player.js` の `LOWER`）。粗く見えないよう、元の画像の大きさ（Anima 768px、Dreamshaper 512px）より大きくはしない。画素数の多い絵に替えれば、上限も自動で上がる。
- 台詞は四隅のどこかに置き、人物の絵とは絶対に重ねない。重ならない置き方のうち、絵と字がなるべく大きいものを自動で選ぶ。同じくらいなら右上、左上、右下、左下の順。人物のある所は、画面を開いたときに絵から調べる（`site/player.js` の `plan`）。
- 読み上げはIrodori-TTS v5。声は女性だけで、題材ごとの気質から決め（`config/voices.json` の `voice`）、作品ごとに手本の声を1つ作って（`data/voices/`）、全場面をその声で読む。話し方は場面の気持ちごとに変える（`delivery`）。
- 手本の声は高さを測り、`pitch_hz` の範囲（195〜300Hz）を外れたら最大6回まで作り直す。言葉の指定だけでは、男性のような低い声になることがあるため。
- 読み上げは文字に起こして台詞と比べ、読み違いが `max_misread` を超えたら最大3回まで読み直す。台詞を書き直した場面は、次の実行で読み直す。
- 声を出しているときは、読み終わって0.7秒後に次の場面へ進む。声を消しているときと、声がまだない場面は3.5秒のまま。
- ブラウザは、画面が一度押されるまで音を出させない。それまでは無音で流れ、最初に画面を押すとその場面から読み始める。「声を消す」で止められ、次に来たときも覚えている。
- 作品は乱数の順で流す。全作品を一巡するまで同じ作品は出ない。
- 背景は人物を切り抜いて淡い単色に載せる。
- 1枚目の絵が10枚そろったシナリオだけが公開される。その後の10枚は別構図、最後の1枚は表紙（いまは保存のみ）。

## モデルとライセンス

| 用途 | モデル | ライセンス |
| --- | --- | --- |
| シナリオ | Gemma 4 12B（QAT 4bit） | Apache 2.0 |
| イラスト | Anima Turbo v1.1（Q4、[anima-cpu](https://github.com/sepiablue-ai/anima-cpu)で実行） | CircleStone Labs 非商用（生成画像は対象外） |
| イラスト（1枚目の参照） | SnapRef v3 | CircleStone Labs 非商用 |
| イラスト | LCM Dreamshaper v7 | MIT |
| イラスト（1枚目の参照） | IP-Adapter Plus（SD1.5） | Apache 2.0 |
| 読み上げ | [Irodori-TTS v5 Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)（音声に聞こえない透かしが入る） | MIT（実在の人の声まねと、人をだます使い方は禁止） |
| 読み違いの確認 | Whisper small | MIT |
| 顔の検出 | deepghs/anime_face_detection | MIT |
| 同じ人物かの判定 | CCIP（deepghs/ccip_onnx） | OpenRAIL |
