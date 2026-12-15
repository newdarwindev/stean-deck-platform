// Run against the generated single HTML files. No external site is visited.
const { chromium } = require("playwright");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const { pathToFileURL } = require("node:url");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const base = path.join(__dirname, "../modules/telemetry");
const games = require(path.join(base, "fixtures/js/index.json"));

// Play through each set of rules using the normal controls and time steps.
// The solver can inspect the board, but never writes its score, tiles or result.
function solve(engine) {
  const hit = (k) => {
    press(k);
    release(k);
  };
  const touch = (i) => point(...center(i));
  const advance = (dt) => {
    g.time += dt;
    tick(dt);
  };
  function route() {
    const queue = [[0, 8, 0, []]],
      seen = new Set();
    while (queue.length) {
      const [a, b, m, seq] = queue.shift(),
        key = [a, b, m].join();
      if (seen.has(key)) continue;
      seen.add(key);
      if (
        a === 62 &&
        m === (1 << g.items.length) - 1 &&
        (mode !== 4 || b === 54)
      )
        return seq;
      for (let d = 0; d < 4; d++) {
        let x = a,
          mask = m;
        do {
          const z = walk(x, d),
            i = g.items.indexOf(z);
          if (z === x || (mode === 3 && i > 0 && !(mask & (1 << (i - 1)))))
            break;
          if (i >= 0) mask |= 1 << i;
          x = z;
        } while (mode === 2 && x !== 62);
        queue.push([x, mode === 4 ? walk(b, d) : b, mask, seq.concat(d)]);
      }
    }
    throw new Error("Unreachable goal");
  }
  if (engine === "route") {
    for (let d of route()) hit(dirs[d]);
  }
  if (engine === "switch") {
    for (let i = 0; i < 70 && state === "playing"; i++) {
      hit("h");
      hit(" ");
    }
  }
  if (engine === "puzzle") {
    for (let i = 0; i < 16 && state === "playing"; i++) {
      if (mode === 0) touch(g.tiles.indexOf(i));
      if (mode === 1 && i < 8) {
        touch(g.tiles.indexOf(i));
        touch(g.tiles.lastIndexOf(i));
      }
      if (mode === 2 && i < 4)
        for (let j = 0; g.tiles[i] && j < 4; j++) touch(4 * i);
      if (mode === 3) touch(g.odd);
      if (mode === 4) {
        const goal = [10, 12, 3, 12, 6, 3, 12, 9, 3, 12, 3, 12, 3, 9, 10, 3];
        for (
          let j = 0;
          j < 4 && g.tiles[i] !== goal[i] && state === "playing";
          j++
        )
          touch(i);
      }
    }
  }
  if (engine === "chime") {
    for (let i = 0; i < 1200 && state === "playing"; i++) {
      advance(0.05);
      if (!g.wait) hit(dirs[g.answer[g.index]]);
    }
  }
  if (engine === "beacon") {
    for (let i = 0; i < 5000 && state === "playing"; i++) {
      advance(0.016);
      if (mode < 2 && Math.abs(g.pos - g.target) < 0.03) hit(" ");
      if (
        mode === 2 &&
        Math.abs(
          (g.step ? 60 + 300 * g.pos : 90 + 540 * g.pos) -
            (g.step ? g.ty : g.tx),
        ) < 25
      )
        hit(" ");
      if (mode === 3 && Math.abs(116 + 488 * g.pos - g.stack.at(-1).x) < 11)
        hit(" ");
      if (mode === 4) {
        if (!g.loading) press(" ");
        else if (g.charge >= g.target) release(" ");
      }
    }
  }
  if (engine === "flight") {
    function steer(dir, delta) {
      const [n, p] = dir;
      release(n);
      release(p);
      if (Math.abs(delta) > 5) press(delta > 0 ? p : n);
    }
    for (let i = 0; i < 7500 && state === "playing"; i++) {
      const arr = g.things
        .filter((a) => !a.pass)
        .sort((a, b) => (mode < 2 ? b.y - a.y : a.x - b.x));
      if (mode < 2) {
        const a = arr.find((a) => a.y < 370);
        if (a) {
          if (mode === 1 && g.ship !== a.kind) hit(" ");
          let target = a.x;
          if (!mode && a.kind) target = a.x < 350 ? 650 : 70;
          steer(["ArrowLeft", "ArrowRight"], target - g.x);
        }
      }
      if (mode === 2 && arr.length)
        steer(["ArrowUp", "ArrowDown"], arr[0].y - g.y);
      if (mode === 3 && arr[0] && arr[0].x < g.x + 136 && g.y >= 335) hit(" ");
      if (mode === 4) {
        const nearest = arr.find((a) => a.x > g.x - 19);
        if (nearest) {
          const y = nearest.bad ? (nearest.y < 200 ? 313 : 80) : nearest.y;
          steer(["ArrowLeft", "ArrowRight"], 144 - g.x);
          steer(["ArrowUp", "ArrowDown"], y - g.y);
        }
      }
      advance(0.018);
    }
  }
  return {
    state,
    score: g.score,
    moves: g.moves,
    round: g.round,
    lives: g.lives,
  };
}
async function main() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "stean-html-"));
  const browser = await chromium.launch({ headless: true });
  let failures = 0;
  try {
    const page = await browser.newPage(),
      errors = [];
    await page.addInitScript(() => {
      let s = 73;
      Math.random = () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
    });
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (req) => {
      if (!req.url().startsWith("file:")) errors.push("external request");
    });
    for (const [name, spec] of Object.entries(games)) {
      const file = path.join(folder, name + ".html");
      fs.writeFileSync(
        file,
        execFileSync("python3", [
          "-B",
          path.join(base, "mock_sources.py"),
          "js",
          name,
        ]),
      );
      try {
        await page.goto(pathToFileURL(file).href);
        await page
          .locator('canvas[data-state="ready"]')
          .waitFor({ timeout: 2300 });
        const viewports = [
          [612, 410],
          [956, 745],
          [1260, 805],
          [380, 600],
        ];
        for (const [width, height] of viewports) {
          await page.setViewportSize({ width, height });
          const layout = await page.evaluate(() => {
            const b = canvas.getBoundingClientRect(),
              rect = document.body;
            return [
              rect.scrollWidth <= innerWidth,
              rect.scrollHeight <= innerHeight,
              b.width > 280,
              b.height > 158,
            ];
          });
          assert(
            layout.every(Boolean),
            "layout at " + width + " " + JSON.stringify(layout),
          );
        }
        await page.setViewportSize({ width: 935, height: 705 });
        await page.locator("#audio").click();
        await page.keyboard.press("Space");
        await page
          .locator('canvas[data-state="playing"]')
          .waitFor({ timeout: 1800 });
        await page.keyboard.press("p");
        await page
          .locator('canvas[data-state="paused"]')
          .waitFor({ timeout: 1800 });
        await page.keyboard.press("p");
        await page
          .locator('canvas[data-state="playing"]')
          .waitFor({ timeout: 1800 });
        if (process.env.STEAN_PREVIEWS) {
          await page.screenshot({
            path: path.join(
              process.env.STEAN_PREVIEWS,
              "html-" + name + ".png",
            ),
          });
        }
        const result = await page.evaluate(solve, spec.engine);
        assert.equal(result.state, "won", JSON.stringify(result));
        await page.keyboard.press("r");
        await page
          .locator('canvas[data-state="playing"]')
          .waitFor({ timeout: 1800 });
        assert.deepEqual(errors, []);
        console.log("PASS", name, JSON.stringify(result));
      } catch (e) {
        console.error(
          "FAIL",
          name,
          e.message.slice(0, 180),
          errors.slice(0, 2),
        );
        failures++;
      }
      errors.length = 0;
    }
  } finally {
    await browser.close();
    fs.rmSync(folder, { recursive: true, force: true });
  }
  console.log(Object.keys(games).length, "games,", failures, "failures");
  if (failures) process.exitCode = 1;
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
