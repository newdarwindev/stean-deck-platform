// Hand-drawn islands. Ice continues until an obstacle or a goal.
const map = [
    ".........",
    ".###.###.",
    "...#.....",
    ".#...###.",
    ".###...#.",
    "...#.###.",
    ".........",
  ],
  square = (i) => [i % 9, Math.floor(i / 9)],
  pixel = (i) => [136 + (i % 9) * 56, 42 + Math.floor(i / 9) * 56],
  open = (i) => i >= 0 && i < 63 && map[Math.floor(i / 9)][i % 9] !== "#";
function walk(i, d) {
  let [x, y] = square(i),
    [dx, dy] = deltas[d];
  if (x + dx < 0 || x + dx >= 9) return i;
  const next = i + dx + 9 * dy;
  return open(next) ? next : i;
}
function init() {
  Object.assign(g, {
    x: 0,
    y: 8,
    items: [8, 42, 54],
    mask: 0,
    moves: 0,
    log: [],
    fog: new Set([0]),
  });
  if (mode === 1) g.items = [24];
  if (mode === 2) g.items = [4, 8, 54];
  if (mode === 3) g.items = [27, 6, 31];
  if (mode === 4) g.items = [];
  meter();
}
function meter() {
  const found = g.items.filter((_, i) => g.mask & (1 << i)).length;
  info(
    (mode === 4
      ? "Blue → bottom right. Pink → bottom left."
      : found === g.items.length
        ? "All set! Head to the gold port."
        : found +
          " of " +
          g.items.length +
          (mode === 3 ? " docks" : " collected")) + " · Space undoes.",
    g.moves + " MOVES",
  );
}
function move(k) {
  if (k === " ") {
    const past = g.log.pop();
    if (past) {
      Object.assign(g, past);
      meter();
      bell(-4);
    }
    return;
  }
  const d = dirs.indexOf(k);
  if (d < 0) return;
  let { x, y, mask } = g;
  do {
    const z = walk(x, d),
      i = g.items.indexOf(z);
    if (i >= 0 && mode === 3 && i > 0 && !(mask & (1 << (i - 1)))) break;
    if (z === x) break;
    if (i >= 0) mask |= 1 << i;
    x = z;
    g.fog.add(z);
    if (mode !== 2 || z === 62) break;
  } while (true);
  if (mode === 4) y = walk(y, d);
  if (x === g.x && y === g.y) {
    bell(-7);
    return;
  }
  g.log.push({ x: g.x, y: g.y, mask: g.mask, moves: g.moves });
  Object.assign(g, { x, y, mask, moves: g.moves + 1 });
  bell(g.items.includes(x) ? 8 : 1);
  meter();
  if (
    x === 62 &&
    mask === (1 << g.items.length) - 1 &&
    (mode !== 4 || y === 54)
  )
    finish();
}
function tick() {
  meter();
}
function point(x, y) {
  let [u, v] = pixel(g.x);
  move(
    dirs[Math.abs(u - x) > Math.abs(v - y) ? (x > u ? 1 : 3) : y > v ? 2 : 0],
  );
}
function paint() {
  const here = pixel(g.x);
  for (let i = 0; i < 63; i++) {
    let [x, y] = pixel(i);
    if (
      mode === 1 &&
      Math.hypot(x - here[0], y - here[1]) > 137 &&
      !g.fog.has(i) &&
      i !== 62
    ) {
      box(x - 26, y - 26, 52, 52, "#19293e");
      disc(x, y, 3, "#3d546b");
      continue;
    }
    if (!open(i)) {
      for (let j = 0; j < 2; j++)
        ring(x, y - 3 + 7 * j, 14, "#386b88", 3, 0.42, 2.35);
      continue;
    }
    box(x - 26, y - 26, 52, 52, mode === 2 ? "#396b85" : "#25425b", 10);
    disc(x, y, 3, "#7792a8");
    const n = g.items.indexOf(i);
    if (n >= 0 && !(g.mask & (1 << n))) {
      if (mode === 3) {
        disc(x, y, 18, mint);
        word(n + 1, x, y, 21, base);
      } else if (mode === 1) {
        ring(x - 7, y - 5, 8, mint, 4);
        stroke(x, y, x + 13, y + 13, mint, 4);
        stroke(x + 9, y + 8, x + 13, y + 4, mint, 3);
      } else if (mode === 2) {
        stroke(x - 10, y - 12, x - 10, y + 16, white, 3);
        box(x - 9, y - 14, 25, 15, blue, 2);
      } else {
        box(x - 17, y - 12, 34, 24, mint, 4);
        stroke(x - 15, y - 10, x, y + 2, base);
        stroke(x + 15, y - 10, x, y + 2, base);
      }
    }
    if (i === 62 || (mode === 4 && i === 54)) {
      box(x - 20, y - 20, 40, 40, gold, 7);
      gem(x, y, 10, mode === 4 && i === 54 ? rose : base);
    }
  }
  if (mode === 4) {
    const [x, y] = pixel(g.y);
    disc(x, y, 17, rose);
    disc(x - 5, y, 4, base);
    disc(x + 5, y, 4, base);
  }
  const [x, y] = here;
  if (mode === 4 && g.x === g.y) {
    ring(x, y, 21, blue, 5);
    return;
  }
  disc(x, y, 17, blue);
  disc(x - 5, y, 4, base);
  disc(x + 5, y, 4, base);
}
