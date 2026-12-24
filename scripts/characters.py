"""1シナリオに1人の登場人物を作る。外見タグは全イラストで同じ文字列を使い回す。"""
import json
import pathlib

PARTS = json.loads((pathlib.Path(__file__).resolve().parent.parent
                    / "config/character_parts.json").read_text("utf-8"))


def make_character(rng):
    pick = {k: rng.choice(v) for k, v in PARTS.items()}
    person = pick["person"]
    tags = [person["tag"], "solo", person["adult"], pick["hair_color"] + " hair", pick["hair_style"],
            pick["eyes"] + " eyes", rng.choice(person["outfits"]), pick["accessory"]]
    return {"name": rng.choice(person["names"]), "pronoun": person["pronoun"],
            "appearance_tags": ", ".join(tags), "image_seed": rng.randrange(2**31)}
