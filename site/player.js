// 訪問者は何もしなくてよい。10ステップ×3.5秒を流し、終わったら乱数で選んだ別のシナリオへ移る。
(async () => {
  const $ = (id) => document.getElementById(id);
  const arts = document.querySelectorAll(".art");
  const res = await fetch("shows.json", { cache: "no-cache" }).catch(() => null);
  const data = res && res.ok ? await res.json() : { shows: [] };
  if (!data.shows.length) {
    $("text").textContent = "ただいま準備中です。";
    $("text").classList.add("empty");
    $("pause").hidden = true;
    return;
  }
  const stepMs = data.seconds_per_step * 1000;
  let show = -1, step = 0, front = 0, left = stepMs, last = performance.now(), paused = false;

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

  // 絵の濃さを32×32のますに分けて測る。0が背景と同じ色、9がいちばん濃い。boxは人物の外枠（0〜1）
  const N = 32, FINE = 96;
  const measure = (img, background) => {
    const c = document.createElement("canvas"); c.width = c.height = FINE;
    const g = c.getContext("2d", { willReadFrequently: true });
    g.imageSmoothingQuality = "high"; g.drawImage(img, 0, 0, FINE, FINE);
    const px = g.getImageData(0, 0, FINE, FINE).data, bg = [1, 3, 5].map((i) => parseInt(background.slice(i, i + 2), 16));
    const ink = new Array(N * N).fill(0), box = [1, 1, 0, 0], k = FINE / N;
    for (let y = 0; y < FINE; y++) for (let x = 0; x < FINE; x++) {
      const at = (y * FINE + x) * 4, d = Math.max(...bg.map((v, i) => Math.abs(px[at + i] - v)));
      ink[Math.floor(y / k) * N + Math.floor(x / k)] += d / (k * k);
      if (d > 24) { box[0] = Math.min(box[0], x / FINE); box[1] = Math.min(box[1], y / FINE); box[2] = Math.max(box[2], (x + 1) / FINE); box[3] = Math.max(box[3], (y + 1) / FINE); }
    }
    return { size: img.naturalWidth, box: box[2] > box[0] ? box : [0, 0, 1, 1], ink: ink.map((d) => Math.min(9, Math.floor((d + 6) / 18))) };
  };
  // 絵を im の位置に置いたとき、四角 r の中がどれだけ濃いか。濃いますほど重く数える
  const inkIn = (pic, im, r) => {
    let sum = 0;
    for (let i = 0; i < 8; i++) for (let j = 0; j < 16; j++) {
      const u = Math.floor((r.x + r.w * (i + .5) / 8 - im.x) / im.d * N), v = Math.floor((r.y + r.h * (j + .5) / 16 - im.y) / im.d * N);
      if (u >= 0 && v >= 0 && u < N && v < N) sum += pic.ink[v * N + u] ** 2 / 3;
    }
    return sum / 128;
  };

  // 配置の決まり:
  // 1. 人物の外枠を画面いっぱいに広げ、画面の中央より少し下に置く（LOWER。画面の高さに対する割合）。粗く見えないよう、元の大きさ（MAX_ZOOM倍）より大きくしない
  // 2. 四隅のうち、いちばん薄い隅に台詞を置く。同じくらいなら右上、左上、右下、左下の順
  // 3. それでも濃い所にかかるなら、絵をあと少しだけ下げ、足りなければ5%ずつ縮める（60%まで）
  const TOP = 46, MAX_ZOOM = 1, PALE = .6, MAX_FONT = 40, LOWER = [.05, .08, .11];
  const plan = (pic, sentences, longest) => {
    const sw = innerWidth, H = innerHeight, tall = sw < H, [x0, y0, x1, y1] = pic.box, max = pic.size * MAX_ZOOM;
    const W = Math.min(sw, max * 1.25, tall ? sw : H * 1.25), ox = (sw - W) / 2;
    const full = Math.min(W * 1.04 / (x1 - x0), (H - TOP) / (y1 - y0), max);
    const size = Math.min(W * .075, (tall ? (H - TOP) * .42 : Math.min(H - TOP, max) * .75) / (longest * 1.08 + .2), MAX_FONT), col = size * 1.8;
    const lens = sentences.map((t) => (bare(t).length * 1.08 + .1) * size), h = Math.max(...lens), gap = Math.max(10, W * .03);
    const right = ox + W - gap - col * 2, left = ox + gap;
    for (let k = 1; ; k -= .05) for (const lower of LOWER) {
      const d = full * k, im = { d, x: ox + (W - (x1 - x0) * d) / 2 - x0 * d, y: 0 };
      // 外枠の中心を中央の少し下に合わせる。大きくて下にはみ出すときは下端で止める
      im.y = Math.min(TOP + (H - TOP) / 2 + H * lower - (y0 + y1) / 2 * d, H - y1 * d);
      const head = im.y + y0 * d, foot = im.y + y1 * d, bottom = Math.min(H - gap - h, tall ? foot : foot - h), top = Math.max(TOP + 6, tall ? head - h : Math.min(head, bottom)); // 絵が小さい画面では、台詞も絵の近くに寄せる
      const best = [[right, top], [left, top], [right, bottom], [left, bottom]]
        .map(([x, y], i) => ({ x, y, ink: inkIn(pic, im, { x, y, w: col * 2, h }) + i * .15 })).reduce((p, q) => (q.ink < p.ink ? q : p));
      const at = [{ x: best.x + col, y: best.y }, { x: best.x, y: best.y }];
      if ((k < .61 && lower === LOWER.at(-1)) || at.every((p, i) => inkIn(pic, im, { ...p, w: col, h: lens[i] }) < PALE)) return { im, at, size };
    }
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
      now = { sentences: s.sentences, pic: ok ? measure(next, background) : { size: 768, box: [0, 0, 1, 1], ink: new Array(N * N).fill(0) } };
      next.classList.toggle("on", ok); arts[front].classList.remove("on"); front = 1 - front;
      [...$("marks").children].forEach((el, i) => el.classList.toggle("on", i <= step));
      $("text").replaceChildren(...s.sentences.map((t) => {
        const el = document.createElement("span");
        el.textContent = bare(t);
        return el;
      }));
      place();
      if (files[step + 1]) new Image().src = files[step + 1];
    };
    waiting = true;
    next.onload = () => swap(true); next.onerror = () => swap(false);
    next.src = files[step];
  };
  const tick = (now) => {
    if (!paused && !waiting && !document.hidden) left -= Math.min(now - last, 250);
    last = now;
    if (left <= 0) {
      left += stepMs;
      if (++step === data.shows[show].steps.length) { step = 0; nextShow(); prepare(); }
      draw();
    }
    requestAnimationFrame(tick);
  };
  addEventListener("resize", place);
  $("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "続ける" : "止める"; };
  nextShow(); prepare(); draw(); requestAnimationFrame(tick);
})();
