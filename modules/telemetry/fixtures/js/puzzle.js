// Five different table puzzles, all keyboard and pointer accessible.
const center = (i) => [219 + (i % 4) * 94, 69 + Math.floor(i / 4) * 94],
  colors = [blue, mint, rose, gold];
function init() {
  Object.assign(g, {
    cursor: 0,
    round: 0,
    first: -1,
    second: -1,
    done: new Set(),
    moves: 0,
  });
  if (mode === 0) g.tiles = randomize(list(16));
  if (mode === 1) g.tiles = randomize([...list(8), ...list(8)]);
  if (mode === 2) g.tiles = list(4).map(() => 1 + rnd(3));
  if (mode === 3) g.odd = rnd(16);
  if (mode === 4) {
    // Solved path from the west inlet at 0 to the east outlet at 15.
    do {
      g.tiles = [10, 12, 3, 12, 6, 3, 12, 9, 3, 12, 3, 12, 3, 9, 10, 3];
      for (let i of list(16)) for (let j = rnd(4); j > 0; j--) rotate(i);
      flood();
    } while (g.wet.has(15) && g.tiles[15] & 2);
  }
  meter();
}
function rotate(i) {
  const t = g.tiles[i];
  g.tiles[i] = ((t << 1) & 15) | (t >> 3);
}
function flood() {
  g.wet = new Set();
  if (!(g.tiles[0] & 8)) return;
  const todo = [0];
  while (todo.length) {
    const n = todo.pop();
    if (g.wet.has(n)) continue;
    g.wet.add(n);
    for (let d = 0; d < 4; d++) {
      const m = n + [-4, 1, 4, -1][d];
      if (m < 0 || m >= 16 || Math.abs((m % 4) - (n % 4)) > 1) continue;
      if (g.tiles[n] & (1 << d) && g.tiles[m] & (1 << ((d + 2) % 4)))
        todo.push(m);
    }
  }
}
function meter() {
  const task = [
    "Next star  " + (g.done.size + 1),
    "Find both copies of each flower",
    "Match the four leaves above the board",
    "Find the broken ring",
    "Rotate the blue inlet toward the outlet",
  ][mode];
  const count =
    mode === 3
      ? g.round + " / 8"
      : mode === 1
        ? g.done.size / 2 + " / 8"
        : g.moves + " MOVES";
  info(task, count);
}
function tick() {
  meter();
}
function move(k) {
  let i = g.cursor,
    d = dirs.indexOf(k);
  if (d >= 0) {
    let [x, y] = deltas[d];
    g.cursor = 4 * ((Math.floor(i / 4) + 4 + y) % 4) + (((i % 4) + x + 4) % 4);
    return;
  }
  if (k !== " " || g.done.has(i)) return;
  g.moves++;
  let won = false,
    good = true;
  if (mode === 0) {
    good = g.tiles[i] === g.done.size;
    if (good) g.done.add(i);
    won = g.done.size === 16;
  }
  if (mode === 1) {
    if (g.second !== -1) {
      g.first = -1;
      g.second = -1;
    }
    if (g.first === -1) g.first = i;
    else if (i !== g.first) {
      if (g.tiles[i] === g.tiles[g.first]) {
        g.done.add(i);
        g.done.add(g.first);
        g.first = -1;
      } else {
        good = false;
        g.second = i;
      }
    }
    won = g.done.size === 16;
  }
  if (mode === 2) {
    let row = Math.floor(i / 4);
    g.tiles[row] = (g.tiles[row] + 1) % 4;
    won = g.tiles.every((v) => v === 0);
  }
  if (mode === 3) {
    good = i === g.odd;
    if (good) {
      g.round++;
      g.odd = (g.odd + 1 + rnd(15)) % 16;
    }
    won = g.round === 8;
  }
  if (mode === 4) {
    rotate(i);
    flood();
    won = g.wet.has(15) && Boolean(g.tiles[15] & 2);
  }
  meter();
  bell(good ? 4 : -5);
  if (!good)
    info(
      mode === 1 ? "Keep looking. Pick a new first tile." : "Try another tile.",
    );
  if (won) finish();
}
function point(x, y) {
  let i = list(16).find((j) => {
    const [a, b] = center(j);
    return Math.max(Math.abs(x - a), Math.abs(y - b)) < 46;
  });
  if (i !== undefined) {
    g.cursor = i;
    move(" ");
  }
}
function paint() {
  if (mode === 0) {
    const order = [...g.done];
    for (let j = 1; j < order.length; j++)
      stroke(...center(order[j - 1]), ...center(order[j]), gold, 3);
  }
  if (mode === 4) {
    stroke(114, 69, 219, 69, blue, 13);
    stroke(501, 351, 609, 351, gold, 13);
  }
  for (const i of list(16)) {
    const [x, y] = center(i),
      v = g.tiles?.[i],
      chosen = i === g.cursor,
      c = chosen ? white : "#253b54";
    if (chosen) box(x - 45, y - 45, 90, 90, c, 16);
    if (mode !== 0 || chosen)
      box(x - 41, y - 41, 82, 82, g.done.has(i) ? "#325e59" : "#1b304a", 12);
    if (mode === 0) {
      const fired = g.done.has(i);
      gem(x, y, 24, fired ? gold : "#305070");
      word(v + 1, x, y, 20, fired ? base : white);
    }
    if (mode === 1) {
      if (i === g.first || i === g.second || g.done.has(i)) {
        const petals = v < 4 ? 4 : 7;
        for (let j = 0; j < petals; j++)
          disc(
            x + 17 * Math.cos((j * tau) / petals),
            y + 17 * Math.sin((j * tau) / petals),
            10,
            colors[v % 4],
          );
        disc(x, y, 11, base);
        word(v + 1, x, y, 13, white);
      } else {
        ring(x, y, 16, "#497090", 3);
        disc(x, y, 4, "#6999b8");
      }
    }
    if (mode === 2) {
      const n = ((i % 4) + 4 - g.tiles[Math.floor(i / 4)]) % 4;
      if (i < 4) {
        disc(x, 12, 10, colors[i]);
        word(i + 1, x, 12, 12, base);
      }
      disc(x, y, 25, colors[n]);
      word(n + 1, x, y, 22, base);
    }
    if (mode === 3) {
      const gap = i === g.odd ? 0.83 - g.round * 0.08 : 0;
      ring(x, y, 25, colors[g.round % 4], 7, i * 1.63, tau - gap);
      disc(x, y, 6, soft);
    }
    if (mode === 4) {
      const line = g.wet.has(i) ? blue : soft;
      deltas.forEach(([dx, dy], d) => {
        if (v & (1 << d)) stroke(x, y, x + dx * 47, y + dy * 47, line, 13);
      });
      disc(x, y, 11, line);
      disc(x, y, 4, base);
    }
  }
}
