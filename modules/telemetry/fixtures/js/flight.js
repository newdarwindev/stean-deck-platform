// Five journeys. Movement uses elapsed time, with a cap on long frames.
function init() {
  Object.assign(g, {
    animate: true,
    score: 0,
    lives: 3,
    ship: 0,
    vy: 0,
    x: [360, 360, 126, 122, 200][mode],
    y: [363, 363, 210, 335, 220][mode],
    cx: 0,
    cy: 0,
    rolling: 0,
    things: [],
    flash: 0,
  });
  if (mode < 2) {
    for (let i = 0; i < 4; i++) spawn(i, 100 - i * 127);
  } else if (mode === 2) {
    for (let i = 0; i < 3; i++) spawn(i, 425 + i * 285);
  } else if (mode === 3) spawn(0, 550);
  else for (let i = 0; i < 5; i++) spawn(i, 495 + i * 126);
  meter();
}
function spawn(i, n) {
  const item = { x: n, y: 75 + rnd(256), id: i, phase: Math.random() * tau };
  if (mode < 2) {
    item.x = 66 + rnd(588);
    item.y = n;
    item.kind = mode === 0 ? Number(Math.random() < 0.25) : rnd(2);
  }
  if (mode === 2) item.y = 115 + rnd(190);
  if (mode === 3) item.y = 337;
  if (mode === 4) item.bad = i % 3 === 1;
  g.things[i] = item;
}
function meter() {
  info(
    [
      "Catch the pears. Avoid the stones.",
      g.ship ? "Matching squares" : "Matching circles",
      "Find a gap in the reef.",
      "Space to jump.",
      "Collect pearls. Avoid the jellyfish.",
    ][mode],
    g.score + " / 8   " + "♥".repeat(g.lives),
  );
}
function score(good) {
  if (good) {
    g.score++;
    bell(g.score);
  } else {
    g.lives--;
    g.flash = 0.25;
    bell(-8);
  }
  meter();
  if (!g.lives || g.score === 8)
    finish(
      g.score === 8,
      g.score === 8
        ? "Safe arrival! All eight collected."
        : "No more lives. Press R to try again.",
    );
}
function move(k) {
  if (k === " " || k === "ArrowUp") {
    if (mode === 1) {
      g.ship ^= 1;
      meter();
      bell(g.ship ? 4 : 0);
    }
    if (mode === 3 && g.y >= 334) {
      g.vy = -495;
      bell(4);
    }
  }
}
function point(x, y) {
  if (mode < 2) {
    g.x = clamp(x, 30, 690);
    if (mode === 1) move(" ");
  }
  if (mode === 2) g.y = clamp(y, 25, 395);
  if (mode === 3) move(" ");
  if (mode === 4) {
    g.cx = clamp(x, 35, 685);
    g.cy = clamp(y, 32, 386);
  }
}
function tick(dt) {
  if (!dt) {
    meter();
    return;
  }
  const dx = held.has("ArrowRight") - held.has("ArrowLeft"),
    dy = held.has("ArrowDown") - held.has("ArrowUp");
  g.flash = Math.max(0, g.flash - dt);
  if (mode < 2) g.x = clamp(g.x + dx * 393 * dt, 35, 685);
  if (mode === 2) g.y = clamp(g.y + dy * 318 * dt, 25, 395);
  if (mode === 3) {
    g.vy += 1130 * dt;
    g.y = Math.min(335, g.y + g.vy * dt);
    if (g.y === 335) g.vy = 0;
  }
  if (mode === 4) {
    if (dx || dy) g.cx = 0;
    if (g.cx) {
      const a = Math.atan2(g.cy - g.y, g.cx - g.x);
      g.x += Math.cos(a) * 268 * dt;
      g.y += Math.sin(a) * 268 * dt;
      if (Math.hypot(g.cy - g.y, g.cx - g.x) < 16) g.cx = 0;
    }
    g.x = clamp(g.x + (dx * 316 - 34) * dt, 25, 695);
    g.y = clamp(g.y + (dy * 293 + Math.cos(2 * g.time) * 26) * dt, 25, 395);
  }
  for (const a of g.things) {
    const i = a.id;
    if (mode < 2) {
      a.y += dt * (133 + g.score * 5);
      if (a.y > g.y - 24 && a.y < g.y + 9 && Math.abs(a.x - g.x) < 49) {
        score(a.kind === g.ship);
        spawn(i, -72);
      } else if (a.y > 429) {
        if (mode === 1 || !a.kind) score(false);
        spawn(i, -44);
      }
    } else if (mode === 2) {
      a.x -= (138 + g.score * 6) * dt;
      if (!a.pass && a.x <= g.x) {
        a.pass = true;
        score(Math.abs(a.y - g.y) < 65);
      }
      if (a.x < -46) spawn(i, a.x + 855);
    } else if (mode === 3) {
      a.x -= dt * (278 + g.score * 14);
      if (!a.pass && a.x <= g.x + 8) {
        a.pass = true;
        score(g.y < 292);
      }
      if (a.x < -36) spawn(i, 540 + rnd(173));
    } else {
      a.x -= dt * (118 + g.score * 4);
      a.y += dt * Math.sin(3 * g.time + a.phase) * 38;
      if (Math.hypot(a.x - g.x, a.y - g.y) < 34) {
        score(!a.bad);
        spawn(i, 753 + rnd(104));
      } else if (a.x < -30) spawn(i, 751);
    }
    if (state !== "playing") break;
  }
}
function paint() {
  for (let j = 0; j < 3; j++) {
    const y = mode === 3 ? 319 : 390;
    for (let i = 0; i < 12; i++)
      disc(
        i * 85 - 56 - ((g.time * (j + 1) * 9) % 85),
        y + j * 32 + 21 * Math.cos(i * 3 + j),
        57,
        "#1c344b #244761 #215164".split(" ")[j],
      );
  }
  if (mode === 3) {
    box(0, 354, 720, 75, "#142c3c", 0);
    stroke(0, 354, 720, 354, mint, 4);
  }
  for (const a of g.things) {
    let { x, y, kind } = a;
    if (mode === 0) {
      if (kind) {
        gem(x, y, 15, rose);
        word("×", x, y, 24, base);
      } else {
        disc(x, y, 16, gold);
        disc(x, y - 11, 10, gold);
        stroke(x, y - 18, x + 6, y - 27, mint, 5);
        disc(x + 9, y - 25, 4, mint);
        disc(x - 6, y - 4, 3, white);
      }
    }
    if (mode === 1) {
      if (kind) box(x - 17, y - 17, 34, 34, gold);
      else disc(x, y, 17, blue);
      disc(x, y, 5, white);
    }
    if (mode === 2) {
      for (const v of [-1, 1]) {
        let b = y + v * 85;
        box(
          x - 24,
          v === 1 ? b + 5 : 0,
          48,
          v === 1 ? 420 - b : b - 5,
          "#425476",
          6,
        );
        box(x - 31, b - 10, 62, 20, rose, 9);
        for (let j = 1; j <= 4; j++) disc(x, b + v * j * 28, 6, "#8091b5");
      }
      if (!a.pass) ring(x, y, 19, mint, 3);
    }
    if (mode === 3) {
      for (let j = 0; j < 4; j++) disc(x + j * 13, y - j * 4, 16 - j * 4, rose);
      disc(x - 4, y, 7, gold);
    }
    if (mode === 4) {
      if (a.bad) {
        for (let k = -1; k < 2; k++)
          stroke(
            x + k * 11,
            y,
            x + k * 13 + Math.sin(g.time * 7) * 4,
            y + 23,
            rose,
            4,
          );
        disc(x, y - 4, 18, rose);
        disc(x - 7, y - 8, 3, base);
        disc(x + 7, y - 8, 3, base);
      } else {
        disc(x, y, 19, "#54d0d42b");
        ring(x, y, 18, mint, 2);
        disc(x, y, 10, white);
        disc(x - 3, y - 3, 4, blue);
      }
    }
  }
  const x = g.x,
    y = g.y;
  if (mode < 2) {
    box(x - 44, y - 7, 88, 27, white, 10);
    box(x - 50, y - 15, 100, 13, tint);
    if (g.ship) box(x - 12, y - 2, 24, 16, "#956323");
    else disc(x, y + 6, 9, "#28587b");
  } else {
    if (mode === 3) {
      disc(x - 15, y + 11, 8, white);
      disc(x + 15, y + 11, 8, white);
    }
    stroke(x - 50, y, x - 18, y, mint, 5);
    box(x - 24, y - 13, 51, 26, white, 12);
    box(x - 6, y - 10, 24, 16, base, 7);
    disc(x + 10, y - 3, 4, tint);
    gem(x - 19, y + 4, 10, tint);
  }
  if (g.flash > 0) box(0, 0, 720, 420, "rgba(255,50,90," + g.flash * 0.7 + ")");
}
