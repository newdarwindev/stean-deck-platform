// The instrument is playable by sight, by ear or both.
const tones = [12, 7, 0, 4],
  colors = [gold, mint, blue, rose];
function init() {
  Object.assign(g, { animate: true, round: 1, lives: 3 });
  phrase();
}
function phrase() {
  const last = g.round + (mode === 4 ? 3 : 1);
  g.notes = list(last).map((_, i) => ({
    k: rnd(4),
    skip: mode === 4 && (i === 1 || i === last - 2),
  }));
  g.answer = g.notes
    .filter((n) => !n.skip)
    .map((n) => (n.k + [0, 0, 2, 1, 0][mode]) % 4);
  if (mode === 1) g.answer.reverse();
  replay();
}
function replay() {
  g.index = 0;
  g.origin = g.time + 0.44;
  g.last = -1;
  g.lit = -1;
  g.wait = true;
  meter();
}
function meter() {
  info(
    g.wait ? "Watch the phrase…" : "Your turn · Space repeats the phrase.",
    "PHRASE " + g.round + " / 5    " + "♥".repeat(g.lives),
  );
}
function tick() {
  if (!g.wait) {
    if (g.time > g.until) g.lit = -1;
    return;
  }
  let t = (g.time - g.origin) / 0.76,
    i = Math.floor(t);
  if (i >= g.notes.length) {
    g.wait = false;
    g.lit = -1;
    meter();
    return;
  }
  if (i < 0) return;
  if (i !== g.last) {
    g.last = i;
    bell(tones[g.notes[i].k]);
  }
  g.lit = t - i < 0.68 ? g.notes[i].k : -1;
}
function move(k) {
  if (k === " ") {
    replay();
    return;
  }
  const n = dirs.indexOf(k);
  if (n === -1 || g.wait) return;
  if (g.answer[g.index] !== n) {
    g.lives--;
    bell(-8);
    meter();
    if (g.lives) {
      replay();
      info("Listen again. The phrase is the same.");
    } else finish(false);
    return;
  }
  g.lit = n;
  g.until = g.time + 0.27;
  bell(tones[n]);
  g.index++;
  if (g.index === g.answer.length) {
    if (g.round === 5) finish();
    else {
      g.round++;
      phrase();
    }
  }
}
function point(x, y) {
  if (y >= 100 && y <= 320 && x > 48 && x < 672)
    move(dirs[Math.floor((x - 48) / 156)]);
}
function paint() {
  const hint = ["Repeat", "Reverse", "Opposite", "Clockwise", "Gold only"][
    mode
  ];
  word(hint.toUpperCase(), 360, 51, 21, tint);
  for (let i = 0; i < 4; i++) {
    const x = 126 + i * 156,
      on = g.lit === i;
    const c =
      mode === 4 && on && g.wait
        ? g.notes[g.last].skip
          ? soft
          : gold
        : colors[i];
    box(x - 70, 106, 140, 207, on ? c : "#233551", 30);
    for (let j = 0; j < 4; j++)
      stroke(
        x - 28 + j * 19,
        234,
        x - 28 + j * 19,
        259 + ((tones[i] + j * 9) % 31),
        on ? base : c,
        8,
      );
    word(arrows[i], x, 174, on ? 85 : 57, on ? base : c);
    if (mode === 4 && g.wait && on)
      word(g.notes[g.last].skip ? "SKIP" : "PLAY", x, 132, 13, base);
  }
  const length = g.wait ? g.notes.length : g.answer.length;
  for (let i = 0; i < length; i++) {
    const x = 360 + (i - (length - 1) / 2) * 39;
    const done = g.wait ? i <= g.last : i < g.index;
    disc(x, 364, 10, done ? tint : "#3a526d");
    if (!g.wait && done) word(arrows[g.answer[i]], x, 364, 14, base);
  }
}
