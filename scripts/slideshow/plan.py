"""今回つくる作品の一覧（Actionsのmatrix）を決める。

自動: 月の本数（30本）を日割りにし、今日までに足りない分だけを作る。失敗や実行漏れは翌日以降に取り戻す。
手動: 指定した本数をまとめて作る。型を指定しなければ、使える型を順に回す。
"""
import argparse
import calendar
import datetime
import json
import math
import os
import random
import subprocess

from template import CFG, load, usable

JST = datetime.timezone(datetime.timedelta(hours=9))


def due(day, days, done, auto=CFG["auto"]):
    """今日までに作っておくべき本数から、もうできた本数を引く。"""
    return max(0, min(auto["max_per_day"], math.ceil(auto["works_per_month"] * day / days) - done))


def made_this_month(tag):
    """今月のReleaseにある、自動で作った動画の数。Releaseがまだ無ければ0。"""
    r = subprocess.run(["gh", "release", "view", tag, "--json", "assets", "-q", ".assets[].name"], capture_output=True, text=True)
    if r.returncode and "release not found" not in r.stderr:
        raise SystemExit(f"Releaseを確かめられませんでした: {r.stderr}")
    return sum(n.startswith("auto-") and n.endswith(".mp4") for n in r.stdout.split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", action="store_true")
    ap.add_argument("--count", default="1")
    ap.add_argument("--template", default="")
    a = ap.parse_args()
    now = datetime.datetime.now(JST)
    tag = f"slideshow-{now:%Y-%m}"
    if a.manual:
        kind, count, offset = "manual", int(float(a.count)), 0
        if not 1 <= count <= CFG["manual_max"]:
            raise SystemExit(f"本数は1〜{CFG['manual_max']}にしてください")
        ids = [load(a.template)["id"]] if a.template else usable()
    else:
        kind, ids, done = "auto", usable(), made_this_month(tag)
        count = due(now.day, calendar.monthrange(now.year, now.month)[1], done) if CFG["auto"]["enabled"] else 0
        offset = done
    if count and not ids:
        raise SystemExit("使える型がありません。Issueの「スライドショーの型」から作ってください")
    works = [{"template": ids[(offset + n) % len(ids)], "seed": random.SystemRandom().randrange(2**31),
              "name": f"{kind}-{now:%Y%m%d-%H%M%S}-{n + 1:02d}"} for n in range(count)]
    print(f"{kind}: {count}本 {[w['template'] for w in works]}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"works={json.dumps(works)}\ncount={count}\ntag={tag}\n")


if __name__ == "__main__":
    main()
