"""描いた絵をログに文字として出す（一時的なもの）。"""
import base64, pathlib, subprocess
for f in subprocess.run(["git", "status", "--porcelain", "-uall", "site/images"], capture_output=True, text=True).stdout.split("\n"):
    if f.endswith(".webp"):
        p = pathlib.Path(f[3:])
        s = base64.b64encode(p.read_bytes()).decode()
        for i in range(0, len(s), 4000):
            print(f"IMG {p.parent.name}-{p.stem} {s[i:i + 4000]}")
