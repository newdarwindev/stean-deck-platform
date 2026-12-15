// Mark the exact instant, then move to a smaller target.
function init() {
  Object.assign(g, {
    animate: true,
    score: 0,
    lives: 4,
    pos: 0,
    step: 0,
    stack: [{ x: 360, w: 208 }],
    loading: false,
    charge: 0,
    light: 0,
  });
  aim();
}
function aim() {
  g.tx = 165 + rnd(391);
  g.ty = 113 + rnd(194);
  g.target = 0.23 + Math.random() * 0.54;
  g.pos = mode === 3 && g.score % 2 ? 1 : 0;
  g.phase = 0;
  g.step = 0;
  g.loading = false;
  g.charge = 0;
  meter();
}
function meter() {
  info(
    [
      "Mark the needle in the gold arc.",
      "Match the two rings.",
      g.step
        ? "Now stop the vertical position."
        : "Stop the horizontal position.",
      "Place the next pontoon.",
      "Hold Space and release on green.",
    ][mode],
    g.score + " / 6   " + "♥".repeat(g.lives),
  );
}
function mark(good) {
  if (good) {
    g.score++;
    g.light = 1;
    bell(g.score + 2);
  } else {
    g.lives--;
    g.light = -1;
    bell(-6);
  }
  meter();
  if (!g.lives || g.score === 6) finish(g.score === 6);
  else aim();
}
function tick(dt) {
  g.light *= Math.exp(-6 * dt);
  g.phase += dt * (0.47 + 0.036 * g.score);
  g.pos = (1 - Math.cos(g.phase * PI)) / 2;
  if (mode === 3 && g.score % 2) g.pos = 1 - g.pos;
  if (g.loading) g.charge = Math.min(1, g.charge + dt * 0.82);
}
function move(k) {
  if (mode === 4) {
    if (k === " " && !g.loading) {
      g.loading = true;
      g.charge = 0;
    }
    if (k === "- " && g.loading)
      mark(Math.abs(g.charge - g.target) <= 0.115 - g.score * 0.009);
    return;
  }
  if (k !== " ") return;
  if (mode === 0 || mode === 1)
    mark(
      Math.abs(g.pos - g.target) <=
        (mode === 0 ? 0.092 : 0.11) - 0.007 * g.score,
    );
  if (mode === 2) {
    if (!g.step) {
      g.lock = 90 + 540 * g.pos;
      g.step = 1;
      g.phase = 0;
      meter();
      bell(3);
    } else
      mark(
        Math.abs(g.lock - g.tx) <= 39 &&
          Math.abs(60 + 300 * g.pos - g.ty) <= 39,
      );
  }
  if (mode === 3) {
    const top = g.stack.at(-1),
      x = 116 + 488 * g.pos;
    const w = top.w - Math.abs(x - top.x);
    if (w >= 28) g.stack.push({ x: (x + top.x) / 2, w });
    mark(w >= 28);
  }
}
function point() {
  press(" ");
}
function paint() {
  const x = 360,
    y = 210;
  if (mode === 0 || mode === 1) {
    const far = (mode === 0 ? 0.092 : 0.11) - g.score * 0.007;
    const angle = (n) => PI * (0.71 + n * 1.58),
      rad = (n) => 49 + n * 119;
    for (let i = 0; i <= 50; i++) {
      const a = angle(i / 50),
        r = 161 - (i % 5 ? 8 : 16);
      stroke(
        x + r * Math.cos(a),
        y + r * Math.sin(a),
        x + 161 * Math.cos(a),
        y + 161 * Math.sin(a),
        soft,
        2,
      );
    }
    if (mode === 0) {
      ring(x, y, 131, "#344961", 16, angle(0), 1.58 * PI);
      ring(x, y, 131, gold, 16, angle(g.target - far), far * 3.16 * PI);
      const a = angle(g.pos);
      stroke(x, y, x + 143 * Math.cos(a), y + 143 * Math.sin(a), white, 6);
      pointer(x, y, 20);
    } else {
      ring(x, y, rad(g.target), "#745d32", far * 238);
      ring(x, y, rad(g.target), gold, 3);
      ring(x, y, rad(g.pos), white, 6);
      disc(x, y, 12, blue);
    }
    word(String(g.score).padStart(2, "0"), x, 351, 26, tint);
  }
  if (mode === 2) {
    const px = g.step ? g.lock : 90 + 540 * g.pos,
      py = 60 + 300 * g.pos;
    for (let i = 0; i < 10; i++)
      stroke(90 + 60 * i, 40, 90 + 60 * i, 380, "#253953");
    for (let i = 0; i < 6; i++)
      stroke(58, 60 + 60 * i, 662, 60 + 60 * i, "#253953");
    box(g.tx - 39, g.ty - 39, 78, 78, "#f0b65255", 9);
    ring(g.tx, g.ty, 24, gold, 3);
    disc(g.tx, g.ty, 5, gold);
    stroke(px, 32, px, 388, white, 4);
    gem(px, 32, 9, white);
    if (g.step) {
      stroke(56, py, 664, py, mint, 4);
      pointer(px, py, 13);
    }
  }
  if (mode === 3) {
    for (let i = 0; i < 4; i++)
      stroke(48, 367 + i * 12, 672, 367 + i * 12, "#2b6480", 4);
    function dock(x, y, w, c) {
      box(x - w / 2, y, w, 35, c, 9);
      stroke(x - w / 2 + 12, y + 12, x + w / 2 - 12, y + 12, "#13233755", 3);
    }
    g.stack.forEach((a, i) =>
      dock(a.x, 324 - i * 44, a.w, i % 2 ? blue : mint),
    );
    if (g.score < 6)
      dock(
        116 + 488 * g.pos,
        324 - g.stack.length * 44,
        g.stack.at(-1).w,
        gold,
      );
  }
  if (mode === 4) {
    let z = 64 + 592 * g.target,
      width = 592 * (0.115 - 0.009 * g.score),
      px = 64 + 592 * g.charge;
    for (let i = 0; i < 80; i++) {
      let n = (i * 53) % 720;
      disc(n, 245 + ((i * i) % 96), 6 + (i % 11), "#23435a");
    }
    box(34, 230, 60, 120, soft, 16);
    box(z - width, 224, width * 2, 129, mint, 15);
    ring(z, 187, 18, mint);
    word("✓", z, 187, 17, mint);
    disc(px, 205 - 134 * Math.sin(PI * g.charge), 19, white);
    box(64, 363, 592, 13, "#344c67");
    box(z - width, 357, width * 2, 25, mint);
    stroke(px, 348, px, 390, white, 6);
  }
  if (Math.abs(g.light) > 0.06) {
    ctx.globalAlpha = Math.abs(g.light);
    word(g.light > 0 ? "✓" : "×", 45, 46, 34, g.light > 0 ? mint : rose);
  }
}
