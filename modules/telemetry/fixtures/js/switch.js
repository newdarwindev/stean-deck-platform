// Each board starts solved and is scrambled by reversible legal moves.
const center = (i) => [216 + (i % 5) * 72, 66 + Math.floor(i / 5) * 72],
  period = mode === 4 ? 3 : 2;
function affected(i, j) {
  const u = Math.abs((i % 5) - (j % 5)),
    v = Math.abs(Math.floor(i / 5) - Math.floor(j / 5));
  return [
    u + v <= 1,
    Math.max(u, v) === 1,
    u === 0 || v === 0,
    u === v,
    v === 0 && u <= 1,
  ][mode];
}
function apply(i) {
  for (const j of list(25))
    if (affected(i, j)) g.tiles[j] = (g.tiles[j] + 1) % period;
  g.times[i] = (g.times[i] + 1) % period;
}
function init() {
  Object.assign(g, {
    cursor: 12,
    tiles: Array(25).fill(0),
    times: Array(25).fill(0),
    moves: 0,
  });
  do {
    for (const i of randomize(list(25)).slice(0, 5 + mode)) apply(i);
  } while (g.tiles.every((n) => n === 0));
  meter();
}
function meter() {
  info(
    "Arrows move · Space flips · H shows a useful tile.",
    g.tiles.filter((v) => !v).length + " / 25   " + g.moves + " MOVES",
  );
}
function tick() {
  meter();
}
function move(k) {
  const i = g.cursor,
    d = dirs.indexOf(k);
  if (d >= 0) {
    const [x, y] = deltas[d];
    g.cursor = 5 * ((Math.floor(i / 5) + 5 + y) % 5) + (((i % 5) + x + 5) % 5);
  }
  if (k === "h") {
    const pos = g.times.findIndex((n) => n !== 0);
    if (pos >= 0) g.cursor = pos;
  }
  if (k === " ") {
    apply(i);
    g.moves++;
    meter();
    bell(2 * (i % 5));
    if (g.tiles.every((n) => n === 0)) finish();
  }
}
function point(x, y) {
  let i = list(25).find((j) => {
    let [a, b] = center(j);
    return Math.max(Math.abs(x - a), Math.abs(y - b)) <= 34;
  });
  if (i !== undefined) {
    g.cursor = i;
    move(" ");
  }
}
function paint() {
  for (const i of list(25)) {
    const [x, y] = center(i),
      n = g.tiles[i],
      target = affected(g.cursor, i);
    const c = [gold, "#7190ac", violet][n];
    if (target || i === g.cursor)
      box(x - 35, y - 35, 70, 70, i === g.cursor ? white : "#618294", 11);
    box(
      x - 32,
      y - 32,
      64,
      64,
      n === 0 ? "#584325" : n === 1 ? "#1f344e" : "#383561",
      9,
    );
    if (mode === 0) {
      for (let j = 0; j < 8; j++)
        disc(
          x + 20 * Math.cos((j * PI) / 4),
          y + 20 * Math.sin((j * PI) / 4),
          2.7,
          c,
        );
      disc(x, y, 12, c);
    }
    if (mode === 1) {
      ring(x, y, 18, c, 3);
      ring(x, y, 10, c, 4);
      disc(x, y, 3, c);
    }
    if (mode === 2) {
      stroke(x - 21, y, x + 21, y, c, 5);
      stroke(x, y - 21, x, y + 21, c, 5);
      disc(x, y, 13, c);
      disc(x, y, 7, base);
    }
    if (mode === 3) {
      gem(x, y, 16, c);
      gem(x, y, 9, base);
    }
    if (mode === 4) {
      for (let j = 0; j < n + 1; j++) gem(x + (j - n / 2) * 13, y, 9, c);
    }
    if (i === g.cursor) {
      disc(x + 21, y - 21, 5, white);
    }
  }
}
