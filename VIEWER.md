# VIEWER — showing the wiring

## Options

| Option | Effort | Pros | Cons |
|---|---|---|---|
| **A. "Copy diagram.json → paste into Wokwi"** | tiny | Real simulator, real part art, student can press Run | Manual paste: new project on wokwi.com → `diagram.json` tab. No official "import by URL" API found **[verify]**. Wokwi VS Code diagram editor is Hobby+/Pro only. |
| **B. Own 2D page with `@wokwi/elements`** | small–medium | Same part drawings as Wokwi (web components, MIT **[verify licence]**), fully ours, no account, works offline, highlights warning pins in red | We draw wires ourselves (orthogonal router, or reuse the Wokwi wire mini-language `v`/`h`/`*`) |
| **C. three.js 3D breadboard** | large | Looks great for a demo; matches a real desk | Needs breadboard placement algorithm + 3D models (licensing: KiCad 3D libs are CC BY-SA w/ exception; easier: own low-poly boxes); weeks of work; adds no correctness |
| D. Fritzing export | medium | Nice breadboard art | .fzz XML, share-alike parts, desktop app |

## Recommendation (MVP)

**A + B together.** A single static page:
1. Left: sketch input. Right: `@wokwi/elements` 2D render of KableSpec (board centred, parts around it, coloured wires
   by rule: GND black, 3V3 red, 5V orange, SDA blue, SCL yellow, signals green).
2. Below: wiring table ("DHT22 SDA → GPIO 15"), **warnings** (red, with Taglish text), **assumptions** (yellow).
3. Buttons: **Copy diagram.json**, **Download**, and a short "how to paste into Wokwi" tip.
Hosting: static files (GitHub Pages / HF Space) calling the Modal endpoint; the rule baseline can run fully in the browser.

## Layout algorithm (deterministic, not the model)

- Board fixed at centre. For each part, find the board side (left/right column) where most of its signal pins are
  (from `board.json` pin x-coordinates) and stack parts on that side, ordered by mean pin y. Rotate parts so pins face the board.
- Wires: start/end at pin coordinates (`board.json` x/y are in mm → px), route with one horizontal + one vertical
  segment, stagger by 4 px to avoid overlap; emit as Wokwi `["h…","v…"]` instructions so the same layout appears in Wokwi.
- Shared nets (GND, I2C bus): star from the nearest board pin.

## Phase 3: breadboard view (still 2D first)

Wokwi has breadboard parts (`wokwi-breadboard`, `wokwi-breadboard-half`, **[verify pin naming, e.g. `bb1:10t.a`]**).
Algorithm: board straddles the centre gap at one end; each part gets its own column block; power rails = 3V3 top /
5V bottom; GND rails both; jumpers from board pins to part columns. Validity check = the breadboard netlist (rows and
rails collapse to nets) must equal KableSpec nets — **reuse the EVAL net comparator**, so a wrong layout is caught
automatically. This is exactly where PCEval says LLMs fail, so it stays algorithmic.

## Phase 4 (stretch): three.js 3D

- Input: the phase-3 breadboard layout (positions in 0.1-inch grid).
- Meshes: low-poly primitives made by us (breadboard box with holes as instanced cylinders, DIP/module boxes with
  labels as textures, header pins); wires as `TubeGeometry` along a raised spline between holes.
- Orbit controls, click a wire → highlight its net + row in the table; warning pins pulse red.
- Budget: ~1–2 weeks evenings; do it only if the 2D viewer and the model gate are done (README Q12).
