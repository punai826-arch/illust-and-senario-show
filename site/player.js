// 訪問者は何もしなくてよい。1場面3.5秒で流し、終わったら乱数で選んだ別のシナリオへ移る。
// 待たずに進みたい人は、画面のどこかを押すか、右矢印キーで次へ送れる。
// 声を出しているときは、秒数ではなく、読み終わって少し間を置いてから次へ進む。
(async () => {
  const $ = (id) => document.getElementById(id);
  const arts = document.querySelectorAll(".art");
  const res = await fetch("shows.json", { cache: "no-cache" }).catch(() => null);
  const data = res && res.ok ? await res.json() : { shows: [] };
  if (!data.shows.length) {
    $("text").textContent = "ただいま準備中です。";
    $("text").classList.add("empty");
    $("pause").hidden = $("next").hidden = true;
    return;
  }
  const stepMs = data.seconds_per_step * 1000;
  let show = -1, step = 0, front = 0, left = stepMs, last = performance.now(), paused = false;

  // 読み上げ。ブラウザは、画面を一度押すまで音を出させない。それまでは無音で流し、最初に押されたときに声を付ける
  const voice = new Audio(), GAP = 700;
  let unlocked = false, muted = false, speaking = false, silence = 0;
  try { muted = localStorage.getItem("muted") === "1"; } catch {}
  const label = () => {
    $("sound").textContent = unlocked && !muted ? "声を消す" : "声を出す";
  };
  const hush = () => { speaking = false; voice.pause(); };
  const speak = () => {
    const src = data.shows[show].steps[step].voice;
    hush();
    if (!src || muted) return;
    if (voice.getAttribute("src") !== src) voice.src = src; else voice.currentTime = 0;
    speaking = true; silence = 0;
    if (paused || document.hidden) return; // 続けるときに読み始める
    voice.play().then(() => { unlocked = true; label(); }, (e) => { if (e.name !== "AbortError") speaking = false; });
  };
  voice.onended = () => { speaking = false; left = GAP; };
  voice.onerror = () => { speaking = false; };
  // 止めたときと、画面が隠れたときは、声も途中で止め、戻ったら続きから読む
  const resume = () => {
    if (paused || document.hidden) voice.pause();
    else if (speaking) voice.play().catch(() => { speaking = false; });
  };
  document.addEventListener("visibilitychange", resume);

  // 作品は乱数の順で流す。全作品を一巡するまで同じ作品は出さず、巡の変わり目でも続けて出さない
  let queue = [];
  const nextShow = () => {
    if (!queue.length) {
      queue = data.shows.map((_, i) => i);
      for (let i = queue.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [queue[i], queue[j]] = [queue[j], queue[i]];
      }
      if (queue.length > 1 && queue[0] === show) queue.push(queue.shift());
    }
    show = queue.shift();
  };

  // 別テイクがあれば乱数で選ぶ。同じ作品が続けて回ってきても、直前と同じ絵は避ける
  const shown = {};
  const pick = (list, key) => {
    const fresh = list.length > 1 ? list.filter((f) => f !== shown[key]) : list;
    return (shown[key] = fresh[Math.floor(Math.random() * fresh.length)]);
  };
  const bare = (t) => t.replace(/^「|」$/g, ""); // 全文が台詞なので、かぎ括弧は画面に出さない

  // 人物が描かれている所を細かいますで調べる。boxは人物の外枠（0〜1）、sumは左上からの累計（四角の中のます数がすぐ分かる）
  const FINE = 192;
  const measure = (img, background) => {
    const c = document.createElement("canvas"); c.width = c.height = FINE;
    const g = c.getContext("2d", { willReadFrequently: true });
    g.imageSmoothingQuality = "high"; g.drawImage(img, 0, 0, FINE, FINE);
    const px = g.getImageData(0, 0, FINE, FINE).data, bg = [1, 3, 5].map((i) => parseInt(background.slice(i, i + 2), 16));
    const box = [1, 1, 0, 0], M = FINE + 1, sum = new Uint32Array(M * M);
    for (let y = 0; y < FINE; y++) for (let x = 0; x < FINE; x++) {
      const at = (y * FINE + x) * 4, drawn = bg.some((v, i) => Math.abs(px[at + i] - v) > 14);
      sum[(y + 1) * M + x + 1] = sum[y * M + x + 1] + sum[(y + 1) * M + x] - sum[y * M + x] + drawn;
      if (drawn) { box[0] = Math.min(box[0], x / FINE); box[1] = Math.min(box[1], y / FINE); box[2] = Math.max(box[2], (x + 1) / FINE); box[3] = Math.max(box[3], (y + 1) / FINE); }
    }
    return { size: img.naturalWidth, box: box[2] > box[0] ? box : [0, 0, 1, 1], sum };
  };
  // 絵を im の位置に置いたとき、四角の中に人物が少しでも入るか
  const hits = (pic, im, l, t, r, b) => {
    const M = FINE + 1, at = (v, o, f) => Math.max(0, Math.min(FINE, f((v - o) / im.d * FINE)));
    const x0 = at(l, im.x, Math.floor), x1 = at(r, im.x, Math.ceil), y0 = at(t, im.y, Math.floor), y1 = at(b, im.y, Math.ceil);
    return x1 > x0 && y1 > y0 && pic.sum[y1 * M + x1] - pic.sum[y0 * M + x1] - pic.sum[y1 * M + x0] + pic.sum[y0 * M + x0] > 0;
  };

  // 配置の決まり:
  // 1. 人物の外枠を画面いっぱいに広げ、中央より少し下に置く（LOWER。画面の高さに対する割合）。粗く見えないよう、元の大きさ（MAX_ZOOM倍）より大きくしない
  // 2. 台詞は四隅のどこかに置く。人物と少しでも重なる置き方は選ばない（CLEARは空ける幅）
  // 3. 重ならない置き方のうち、絵と字がなるべく大きいものを選ぶ。同じくらいなら右上、左上、右下、左下の順
  const TOP = 46, MAX_ZOOM = 1, MAX_FONT = 40, CLEAR = 6, LOWER = [.05, .08, .11], FONT = [1, .92, .84, .76];
  const plan = (pic, sentences, longest) => {
    const sw = innerWidth, H = innerHeight, tall = sw < H, [x0, y0, x1, y1] = pic.box, max = pic.size * MAX_ZOOM;
    const W = Math.min(sw, max * 1.25, tall ? sw : H * 1.25), ox = (sw - W) / 2, gap = Math.max(10, W * .03);
    if (!sentences.length) {
      const d = Math.min(W * 1.04 / (x1 - x0), (H - TOP) / (y1 - y0), max);
      return {
        im: {
          d,
          x: ox + (W - (x1 - x0) * d) / 2 - x0 * d,
          y: TOP + ((H - TOP) - (y1 - y0) * d) / 2 - y0 * d,
        },
        at: [],
      };
    }
    const full = Math.min(W * 1.04 / (x1 - x0), (H - TOP) / (y1 - y0), max);
    const base = Math.min(W * .075, (tall ? (H - TOP) * .42 : Math.min(H - TOP, max) * .75) / (longest * 1.08 + .2), MAX_FONT);
    let best = null;
    for (let k = 1; k > .1 && !(best && best.score > k); k -= .025) for (const f of FONT) for (const [n, lower] of LOWER.entries()) {
      const size = base * f, col = size * 1.8, lens = sentences.map((t) => (bare(t).length * 1.08 + .1) * size), h = Math.max(...lens);
      const d = full * k, im = { d, x: ox + (W - (x1 - x0) * d) / 2 - x0 * d };
      // 外枠の中心を中央の少し下に合わせる。大きくて下にはみ出すときは下端で止める
      im.y = Math.min(TOP + (H - TOP) / 2 + H * lower - (y0 + y1) / 2 * d, H - y1 * d);
      const head = im.y + y0 * d, foot = im.y + y1 * d, right = ox + W - gap - col * 2, left = ox + gap;
      const bottom = Math.min(H - gap - h, tall ? foot : foot - h), top = Math.max(TOP + 6, tall ? head - h : Math.min(head, bottom)); // 絵が小さい画面では、台詞も絵の近くに寄せる
      [[right, top], [left, top], [right, bottom], [left, bottom]].forEach(([x, y], i) => {
        const score = k - (1 - f) * .6 - n * .02 - i * .02;
        if (best && best.score >= score) return;
        const at = [{ x: x + col, y }, { x, y }];
        if (at.some((p, j) => hits(pic, im, p.x + (col - size) / 2 - CLEAR, p.y - CLEAR, p.x + (col + size) / 2 + CLEAR, p.y + lens[j] + CLEAR))) return;
        best = { im, at, size, score };
      });
    }
    return best;
  };

  let files = [], longest = 18, now = null, waiting = false;
  const prepare = () => {
    const s = data.shows[show];
    files = s.steps.map((t, i) => pick(t.images, `${show}-${i}`));
    longest = Math.max(...s.steps.flatMap((t) => t.sentences.map((x) => bare(x).length))); // 字の大きさは作品の間そろえる
    document.documentElement.style.setProperty("--bg", s.background);
    $("title").textContent = s.title;
    // 何場面目かの目印。驚き・暴走・後悔・謝罪の変わり目で間をあける
    $("marks").replaceChildren(...s.steps.map((t, i, all) => {
      const el = document.createElement("i");
      el.classList.toggle("gap", i > 0 && t.phase !== all[i - 1].phase);
      return el;
    }));
  };
  const place = () => {
    if (!now) return;
    const p = plan(now.pic, now.sentences, longest);
    Object.assign(arts[front].style, { left: `${p.im.x}px`, top: `${p.im.y}px`, width: `${p.im.d}px`, height: `${p.im.d}px` });
    // 絵の端で切れている側だけ、淡くぼかして切り口を見せない
    const [x0, y0, x1, y1] = now.pic.box, cut = (on, a) => (on ? a : 0);
    const mask = `linear-gradient(transparent, #000 ${cut(y0 < .02, 5)}%, #000 ${100 - cut(y1 > .98, 9)}%, transparent), linear-gradient(90deg, transparent, #000 ${cut(x0 < .02, 5)}%, #000 ${100 - cut(x1 > .98, 5)}%, transparent)`;
    Object.assign(arts[front].style, { maskImage: mask, maskComposite: "intersect", webkitMaskImage: mask, webkitMaskComposite: "source-in" });
    [...$("text").children].forEach((el, i) => Object.assign(el.style, { left: `${p.at[i].x}px`, top: `${p.at[i].y}px`, fontSize: `${p.size}px` }));
  };
  // 絵が届いてから、絵と台詞を同時に替える。届くまでは時計を止める
  const draw = () => {
    const s = data.shows[show].steps[step], next = arts[1 - front], background = data.shows[show].background;
    const swap = (ok) => {
      next.onload = next.onerror = null; waiting = false;
      now = { sentences: s.sentences, pic: ok ? measure(next, background) : { size: 768, box: [0, 0, 1, 1], sum: new Uint32Array((FINE + 1) ** 2) } };
      next.classList.toggle("on", ok); arts[front].classList.remove("on"); front = 1 - front;
      [...$("marks").children].forEach((el, i) => el.classList.toggle("on", i <= step));
      $("text").replaceChildren(...s.sentences.map((t) => {
        const el = document.createElement("span");
        el.textContent = bare(t);
        return el;
      }));
      place(); speak();
      if (files[step + 1]) new Image().src = files[step + 1];
      const ahead = data.shows[show].steps[step + 1];
      if (ahead && ahead.voice && !muted) fetch(ahead.voice).catch(() => {}); // 次の声を先に取っておく
    };
    waiting = true; hush();
    next.onload = () => swap(true); next.onerror = () => swap(false);
    next.src = files[step];
  };
  const advance = () => {
    if (++step === data.shows[show].steps.length) { step = 0; nextShow(); prepare(); }
    draw();
  };
  // 手動で次へ送る。送った場面も3.5秒まるごと見せる。止めている間は、送っても止めたまま。絵が届く前の連打は数えない
  const skip = () => {
    if (waiting) return;
    left = stepMs;
    advance();
  };
  const tick = (now) => {
    if (!paused && !waiting && !speaking && !document.hidden) left -= Math.min(now - last, 250);
    // 声が8秒届かないときは、待たずに無音で進む
    if (speaking && !paused && !document.hidden) { silence = voice.currentTime ? 0 : silence + Math.min(now - last, 250); if (silence > 8000) hush(); }
    last = now;
    if (left <= 0) {
      left += stepMs;
      advance();
    }
    requestAnimationFrame(tick);
  };
  addEventListener("resize", place);
  $("pause").onclick = () => { paused = !paused; resume(); $("pause").textContent = paused ? "続ける" : "止める"; };
  $("sound").hidden = !data.shows.some((s) => s.steps.some((t) => t.voice));
  $("sound").onclick = () => {
    muted = unlocked && !muted;
    try { localStorage.setItem("muted", muted ? "1" : "0"); } catch {}
    left = stepMs;
    if (!waiting) speak(); // 絵を待っている間は、絵が届いたときに読む
    label();
  };
  // 「次へ」のボタンもここで受ける。声がまだ出せていないときの最初の一押しは、送らずに今の場面から読み始める
  $("stage").onclick = (e) => {
    if (e.target.closest("#pause, #sound")) return;
    const first = !unlocked && !muted && !paused && !waiting && data.shows[show].steps[step].voice;
    if (first && !e.target.closest("#next")) { left = stepMs; speak(); } else skip();
  };
  label();
  addEventListener("keydown", (e) => { if (e.key === "ArrowRight" && !e.altKey && !e.ctrlKey && !e.metaKey) skip(); });
  nextShow(); prepare(); draw(); requestAnimationFrame(tick);
})();
