"""モデルを使わずに確かめられる所のテスト。 python3 -m unittest discover tests"""
import copy
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/slideshow"))
import plan
import scenario
import template as tp

SAMPLE = json.loads((tp.TEMPLATES / "sample-teacher.json").read_text("utf-8"))


def changed(**kw):
    t = copy.deepcopy(SAMPLE)
    for k, v in kw.items():
        a, _, b = k.partition("__")
        if b:
            t[a][b] = v
        else:
            t[a] = v
    return t


def form_body(**over):
    """Issueフォームから送られる本文を、実際のフォームの見出しから組み立てる。"""
    form = (ROOT / ".github/ISSUE_TEMPLATE/slideshow.yml").read_text("utf-8")
    labels = [json.loads(x) for x in re.findall(r"^      label: (.+)$", form, re.M)]
    v = {"型の名前": "試し", "上の立場": "店長", "下の立場": "お客さん", "イラスト側の立場": "下（イラスト側が下の立場）",
         "イラスト側の年齢": "３４歳", "イラスト側の属性": "女性、茶髪", "イラスト側の服装": "青いワンピース", "服飾小物": "丸い眼鏡\n- 腕時計",
         "構図": "下から", "対象物リスト": "牛乳パン\n赤いマフラー"}
    for i in range(1, 7):
        v[f"{i}枚目の感情"], v[f"{i}枚目の意図"] = "喜び", "説明"
    v.update(over)
    return "\r\n\r\n".join(f"### {x}\r\n\r\n{v.get(x, '_No response_')}" for x in labels), labels


class Template(unittest.TestCase):
    def test_sample_is_valid(self):
        self.assertEqual(tp.problems(SAMPLE), [])

    def test_form(self):
        body, labels = form_body()
        t = tp.from_issue(body)
        self.assertEqual(tp.problems(t), [])
        self.assertEqual(t["illustration"]["age"], 34)
        self.assertEqual(t["relation"]["illustration"], "lower")
        self.assertEqual(t["accessories"], ["丸い眼鏡", "腕時計"])
        self.assertEqual(len(t["slides"]), 6)
        self.assertEqual(tp.candidates(t), ["牛乳パン", "赤いマフラー"])
        self.assertEqual(t["bgm"], "なし")

    def test_form_choices_match_config(self):
        form = (ROOT / ".github/ISSUE_TEMPLATE/slideshow.yml").read_text("utf-8")
        for names in (tp.EMOTIONS, tp.INTENTS, tp.CFG["compositions"]):
            self.assertIn("options: [" + ", ".join(f'"{n}"' for n in names) + "]", form)

    def test_limits(self):
        for bad in (changed(illustration__age=19), changed(illustration__age="二十"), changed(accessories=["帽子"] * 6),
                    changed(composition="横から"), changed(slides=SAMPLE["slides"][:5]), changed(slides=SAMPLE["slides"] * 2),
                    changed(bgm="../settings.json")):
            self.assertTrue(tp.problems(bad))
        self.assertEqual(tp.problems(changed(slides=SAMPLE["slides"] + SAMPLE["slides"][:3])), [])  # 3枚追加

    def test_fixed_bans(self):
        for bad in (changed(targets=["マフラー", "下着"]), changed(targets=["太もも"]), changed(illustration__attributes="17歳の女性"), changed(illustration__outfit="セーラー服"),
                    changed(illustration__attributes="女子高校生"), changed(targets=["school uniform"]), changed(note="脱ぐ場面")):
            self.assertTrue(tp.problems(bad))
        for ok in ("テキスト", "牛乳", "カロリー表", "フロリダの地図", "胸ポケットのペン", "裸眼", "エキスパートの本", "スケッチ"):
            self.assertIsNone(tp.unsafe(ok), ok)

    def test_restrictions_file_is_used(self):
        self.assertTrue(set(tp.LIMITS["対象物が体の部位のとき使えない意図"]) <= set(tp.INTENTS))
        self.assertGreaterEqual(tp.AGES[0], 20)
        for rule in tp.LIMITS["シナリオへの指示"]:
            self.assertIn(rule, scenario.rules(changed(target="マフラー")))

    def test_spoken(self):
        for line, want in (("えっ！？本当！", "えっ？本当。"), ("本当ですか？！", "本当ですか？"), ("どうぞ！！", "どうぞ。"), ("はい", "はい。"), ("あの…", "あの…")):
            self.assertEqual(tp.spoken(line), want)

    def test_body_target(self):
        self.assertEqual(tp.problems(changed(targets=["鼻"])), [])
        refused = copy.deepcopy(SAMPLE["slides"])
        refused[2]["intent"] = "拒否"
        self.assertTrue(tp.problems(changed(targets=["鼻"], slides=refused)))
        self.assertEqual(tp.problems(changed(slides=refused)), [])

    def test_issue_events(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tp, "TEMPLATES", pathlib.Path(d)):
            def send(action, body=""):
                e, r = pathlib.Path(d, "event"), pathlib.Path(d, "reply")
                e.write_text(json.dumps({"action": action, "issue": {"number": 12, "body": body}}))
                with mock.patch.object(sys, "argv", ["x", "--event", str(e), "--reply", str(r)]):
                    tp.main()
                return r.read_text("utf-8")
            saved = pathlib.Path(d, "issue-12.json")
            self.assertIn("保存できません", send("opened", form_body(**{"イラスト側の年齢": "18"})[0]))
            self.assertFalse(saved.exists())
            self.assertIn("issue-12", send("edited", form_body()[0]))
            self.assertEqual(tp.usable(), ["issue-12"])
            send("closed")
            self.assertEqual(tp.usable(), [])
            send("reopened")
            self.assertEqual(tp.usable(), ["issue-12"])


class Plan(unittest.TestCase):
    def test_targets_are_random(self):
        import random
        names = tp.candidates(SAMPLE)  # 型のリストが空なので共通リスト
        self.assertGreater(len(names), 1)
        self.assertFalse([n for n in names if n.startswith("#")])
        got = plan.pick_targets(["sample-teacher"] * len(names), random.Random(1))
        self.assertEqual(sorted(got), sorted(names))  # 1回の中では重ならない
        firsts = {plan.pick_targets(["sample-teacher"], random.Random(s))[0] for s in range(200)}
        self.assertEqual(firsts, set(names))  # どれも選ばれうる
        self.assertEqual(plan.pick_targets(["sample-teacher"] * 2, random.Random(1), "赤い傘"), ["赤い傘"] * 2)
        with self.assertRaises(SystemExit):
            plan.pick_targets(["sample-teacher"], random.Random(1), "下着")

    def test_common_list_skips_unusable(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, "targets.txt").write_text("# メモ\n鼻\n\n下着\n傘\n傘\n", "utf-8")
            with mock.patch.object(tp, "CONF", pathlib.Path(d)):
                self.assertEqual(tp.candidates(SAMPLE), ["鼻", "傘"])
                self.assertEqual(tp.candidates({"slides": [{"intent": "拒否"}]}), ["傘"])

    def test_thirty_a_month(self):
        for days in (28, 30, 31):
            done = 0
            for day in range(1, days + 1):
                if day not in (5, 6):  # 2日失敗しても取り戻す
                    done += plan.due(day, days, done)
            self.assertEqual(done, 30)


class Scenario(unittest.TestCase):
    def test_budget_fits_length(self):
        for slides in (SAMPLE["slides"], SAMPLE["slides"] + SAMPLE["slides"][:3]):
            low, top = scenario.budget(slides)
            self.assertTrue(8 <= low < top <= 24, (low, top))

    def test_check(self):
        talk, mute = {"intent": "説明"}, {"intent": "無言"}
        t = {"prohibitions": ["専門用語"]}
        self.assertEqual(scenario.check({"line": "これをどうぞ、お守りです。"}, talk, t, 8, 20), [])
        self.assertTrue(scenario.check({"line": "短い"}, talk, t, 8, 20))
        self.assertTrue(scenario.check({"line": "それは専門用語の説明ですよ"}, talk, t, 8, 20))
        self.assertTrue(scenario.check({"line": "あ"}, mute, t, 8, 20))


if __name__ == "__main__":
    unittest.main()
