"""1シナリオに1人の登場人物を作る。外見タグは全イラストで同じ文字列を使い回す。"""
import json
import pathlib

CONFIG = pathlib.Path(__file__).resolve().parent.parent / "config"
PARTS = json.loads((CONFIG / "character_parts.json").read_text("utf-8"))
MODELS = json.loads((CONFIG / "image_prompts.json").read_text("utf-8"))["models"]


def outfits_for(person, image_model):
    """Dreamshaperは浴衣や甚平だと床や敷物まで描くので、洋服だけにする。"""
    avoid = MODELS[image_model].get("avoid_outfits", [])
    return [o for o in person["outfits"] if not any(a in o for a in avoid)]


def make_character(rng, image_model):
    pick = {k: rng.choice(v) for k, v in PARTS.items()}
    person = pick["person"]
    tags = [person["tag"], "solo", person["adult"], pick["hair_color"] + " hair", pick["hair_style"],
            pick["eyes"] + " eyes", rng.choice(outfits_for(person, image_model)), pick["accessory"]]
    return {"name": rng.choice(person["names"]), "pronoun": person["pronoun"],
            "appearance_tags": ", ".join(tags), "image_seed": rng.randrange(2**31)}
