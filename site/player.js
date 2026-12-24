// 訪問者は何もしなくてよい。10ステップ×6秒を流し、終わったら次のシナリオへ移る。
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
  let show = 0, step = 0, front = 0, left = stepMs, last = performance.now(), paused = false;

  // 別テイクがあれば乱数で選ぶ。同じ作品が続けて回ってきても、直前と同じ絵は避ける
  const shown = {};
  const pick = (list, key) => {
    const fresh = list.length > 1 ? list.filter((f) => f !== shown[key]) : list;
    return (shown[key] = fresh[Math.floor(Math.random() * fresh.length)]);
  };
  let files = [];
  const prepare = () => {
    files = data.shows[show].steps.map((s, i) => pick(s.images, `${show}-${i}`));
    document.documentElement.style.setProperty("--bg", data.shows[show].background);
    $("title").textContent = data.shows[show].title;
    // 何場面目かの目印。驚き・暴走・後悔・謝罪の変わり目で間をあける
    $("marks").replaceChildren(...data.shows[show].steps.map((s, i, all) => {
      const el = document.createElement("i");
      el.classList.toggle("gap", i > 0 && s.phase !== all[i - 1].phase);
      return el;
    }));
  };
  const draw = () => {
    const s = data.shows[show].steps[step];
    [...$("marks").children].forEach((el, i) => el.classList.toggle("on", i <= step));
    const next = arts[1 - front];
    next.onload = () => { next.classList.add("on"); arts[front].classList.remove("on"); front = 1 - front; next.onload = null; };
    next.src = files[step];
    $("text").replaceChildren(...s.sentences.map((t) => {
      const el = document.createElement("span");
      el.textContent = t.replace(/^「|」$/g, ""); // 全文が台詞なので、かぎ括弧は画面に出さない
      return el;
    }));
    if (files[step + 1]) new Image().src = files[step + 1];
  };
  const tick = (now) => {
    if (!paused && !document.hidden) left -= Math.min(now - last, 250);
    last = now;
    if (left <= 0) {
      left += stepMs;
      if (++step === data.shows[show].steps.length) { step = 0; show = (show + 1) % data.shows.length; prepare(); }
      draw();
    }
    requestAnimationFrame(tick);
  };
  $("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "続ける" : "止める"; };
  prepare(); draw(); requestAnimationFrame(tick);
})();
