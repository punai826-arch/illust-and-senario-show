"""イラスト、字幕、声、BGMを1本のmp4にする。声が終わったところで次のスライドへ移る。"""
import argparse
import json
import pathlib
import subprocess

from PIL import Image, ImageColor, ImageDraw, ImageFont

from template import BLANK, CFG, CONF

V = CFG["video"]
RATE = 44100


def font(size):
    for path in (V["font"], "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf"):
        if pathlib.Path(path).exists():
            return ImageFont.truetype(path, size)
    raise SystemExit("日本語フォントがありません（fonts-noto-cjk を入れてください）")


def wrap(text, f, width):
    """幅に収まるように折り返す。行頭に句読点や小さい字を置かない。1字だけの行も作らない。"""
    count = 1
    while True:
        size = -(-len(text) // count)
        lines, rest = [], text
        while rest:
            cut = size
            while cut < len(rest) and rest[cut] in "、。！？…ー〜・ぁぃぅぇぉっゃゅょァィゥェォッャュョ":
                cut += 1
            lines.append(rest[:cut])
            rest = rest[cut:]
        if all(f.getlength(x) <= width for x in lines) or size <= 2:
            return lines
        count += 1


def frame(im, line, full):
    """1枚分の画面。ふつうは上に絵、下に字幕。接写は画面いっぱいに出し、字幕を下に重ねる。"""
    W, H = V["width"], V["height"]
    color = ImageColor.getrgb(CFG["background"]["color"])
    page = Image.new("RGB", (W, H), color)
    k = max(W / im.width, H / im.height) if full else W / im.width
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    page.paste(im, ((W - im.width) // 2, (H - im.height) // 2 if full else 0))
    draw = ImageDraw.Draw(page, "RGBA")
    if not full:
        draw.rectangle([0, im.height, W, H], fill=tuple(round(c * .9) for c in color))
    if line:
        f = font(V["font_size"])
        lines, step = wrap(line, f, W - 200), round(V["font_size"] * 1.5)
        tall = step * len(lines)
        middle = H - 300 if full else (im.height + H) // 2
        top = middle - tall // 2
        if full:
            draw.rounded_rectangle([50, top - 45, W - 50, top + tall + 35], 36, fill=(255, 255, 255, 225))
        for i, x in enumerate(lines):
            draw.text((W / 2, top + step * i + step / 2), x, font=f, fill=(58, 46, 42), anchor="mm")
    return page


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = pathlib.Path(a.work)
    work = json.loads((out / "work.json").read_text("utf-8"))
    args, graph, starts, clock = [], [], [], 0.0
    for s in work["slides"]:
        i = s["slide"]
        # 声の長さに短い間を足したところで切り替える。コマの境目に合わせ、音と絵をずらさない
        seconds = s["voice_seconds"] + CFG["gap_seconds"] if s["line"] else CFG["silent_seconds"]
        frames = round(seconds * V["fps"])
        s["start"], s["seconds"] = round(clock, 3), round(frames / V["fps"], 3)
        page = out / f"page{i:02d}.png"
        frame(Image.open(out / f"{i:02d}.png").convert("RGB"), s["line"], i == CFG["target_slide"]).save(page)
        n = len(args)
        args.append(["-loop", 1, "-framerate", V["fps"], "-t", frames / V["fps"], "-i", page])
        args.append(["-i", out / f"{i:02d}.wav"] if s["line"] else ["-f", "lavfi", "-t", "1", "-i", f"anullsrc=r={RATE}:cl=mono"])
        graph += [f"[{n}:v]trim=end_frame={frames},format=yuv420p,setsar=1[v{i}]",
                  f"[{n + 1}:a]aresample={RATE},aformat=channel_layouts=mono,apad,atrim=0:{frames / V['fps']:.6f},asetpts=PTS-STARTPTS[a{i}]"]
        starts.append(f"[v{i}][a{i}]")
        clock += frames / V["fps"]
    graph.append("".join(starts) + f"concat=n={len(starts)}:v=1:a=1[v][voice]")
    bgm = work["template"].get("bgm") or "なし"
    if bgm not in BLANK:
        n = len(args)
        args.append(["-stream_loop", -1, "-i", CONF / "bgm" / bgm])
        graph += ["[voice]asplit[voice1][key]",
                  f"[{n}:a]aresample={RATE},aformat=channel_layouts=mono,loudnorm=I=-16:TP=-2,aresample={RATE},volume={CFG['bgm_volume_db'] + 10}dB,atrim=0:{clock:.3f},afade=t=in:d=0.5,afade=t=out:st={max(clock - 1.2, 0):.3f}:d=1.2[low]",
                  "[low][key]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=400[bgm]",
                  "[voice1][bgm]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[sound]"]
    else:
        graph.append("[voice]anull[sound]")
    ffmpeg(*(x for g in args for x in g), "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[sound]", "-c:v", "libx264", "-preset", "medium",
           "-crf", 20, "-tune", "stillimage", "-r", V["fps"], "-c:a", "aac", "-b:a", "160k", "-ac", 2, "-movflags", "+faststart", "-t", f"{clock:.3f}", a.out)
    work["seconds"] = round(clock, 2)
    (out / "work.json").write_text(json.dumps(work, ensure_ascii=False, indent=2) + "\n", "utf-8")
    goal = CFG["total_seconds"] * len(work["slides"]) / CFG["slides_default"]
    print(f"{a.out} {clock:.1f}秒")
    if not goal * .75 <= clock <= goal * 1.25:
        print(f"::warning::長さが目安（{goal:.0f}秒前後）から外れました: {clock:.1f}秒")


if __name__ == "__main__":
    main()
