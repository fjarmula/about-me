// The scene behind the page. It decides where every dot belongs: in a picture,
// in the layers of the assistant or in the timeline, and moves them between.
import { Dots } from "./dots.js";
import { Shapes } from "./shapes.js";
import {
  SHEETS,
  atRest,
  inRoute,
  layerGeometry,
  questionAtRouter,
  readingSources,
} from "./layers.js";
import { Timeline } from "./timeline.js";
import { COUNT, clamp, order, smooth } from "./random.js";

const CREAM = [251, 246, 234];
const BROWN = [35, 18, 8];
const FERN = [0, 78, 16];

// The progress is the number of screens scrolled.
const TIMELINE_OPENS = 1.8; // where the names of the steps appear
const HOLD_MS = 650; // how long a step stays readable while waiting
const HURRY_MS = 280; // the same once the answer is on the page
const SHORT = 520; // the height of a phone on its side, as in the stylesheet
const STIR_MS = 1000; // how often waiting dots change places

const LAYER_NOTES = {
  documents: "what he wrote about himself",
  github: "his public repositories",
};

export class Stage {
  constructor({ canvas, labels, events, tone, narrow, calm, textEdge, textTop, safeLeft, safeRight }) {
    this.labels = {
      root: labels,
      router: labels.querySelector('[data-layer="router"]'),
      documents: labels.querySelector('[data-layer="documents"]'),
      github: labels.querySelector('[data-layer="github"]'),
    };
    this.events = events;
    this.narrow = narrow;
    this.textEdge = textEdge;
    this.textTop = textTop;
    this.safeLeft = safeLeft;
    this.safeRight = safeRight;
    this.dots = new Dots(canvas, { calm });
    this.calm = this.dots.calm;
    this.dots.beforeFrame = (seconds) => this.beforeFrame(seconds);
    this.shapes = new Shapes(tone);
    this.timeline = new Timeline(events);

    this.mode = "portrait"; // portrait, apart, asking or answer
    this.shown = "portrait"; // the picture of the last answer
    this.talking = false; // true from the first question on
    this.arrange = () => this.picture("portrait");
    this.progress = 0;
    this.wantedProgress = 0;
    this.warmth = 0; // 0: accent dots are brown, 1: they are green
    this.steps = [];
    this.forget();
    this.onProgress = () => {};

    this.paint();
    this.resize();
    this.dots.settle();
    this.dots.appear();
    new ResizeObserver(() => this.resize()).observe(canvas);
    // The names on the timeline have their real width only in their own font.
    document.fonts?.ready.then(() => this.layOut());
  }

  /* ---------- layout ---------- */

  resize() {
    const { dots } = this;
    const { clientWidth, clientHeight } = dots.canvas;
    if (!clientWidth || (clientWidth === dots.width && clientHeight === dots.height)) return;
    const narrow = this.narrow();
    const turned = clientWidth !== dots.width;
    this.isNarrow = narrow;
    this.isShort = clientHeight <= SHORT;
    dots.resize(this.dotSize(clientHeight));
    this.layOut();
    // Dots glide when a keyboard opens, but a new width would only smear them.
    if (turned) dots.settle();
    dots.draw();
  }

  /** On a small screen the dots are smaller too, or they would fill the face. */
  dotSize(height) {
    if (this.isNarrow) return 1.25 * clamp(height / 740, 0.6);
    return this.isShort ? 1.2 : 1.9;
  }

  layOut() {
    const { height } = this.dots;
    const width = this.dots.width - this.safeRight();
    this.edge = this.textEdge();
    this.timeline.resize(width, height, this.isNarrow, this.edge, this.safeLeft());
    this.geometry = layerGeometry(width, height, {
      narrow: this.isNarrow,
      short: this.isShort,
      textEdge: this.edge,
    });
    this.placeLabels();
    this.homes = this.arrange(0);
    this.nextHomes = null;
    this.place();
    this.dots.wake();
  }

  placeLabels() {
    const { x, halfWidth, y } = this.geometry;
    const [gap, lift] = this.isNarrow ? [6, 14] : [16, 20];
    ["router", "documents", "github"].forEach((name, sheet) => {
      this.labels[name].style.transform =
        `translate(${x + halfWidth + gap}px, ${y[sheet] - lift}px)`;
    });
  }

  picture(name) {
    const { height: H } = this.dots;
    const W = this.dots.width - this.safeRight();
    const shape = this.shapes.get(name);
    let scale;
    let left;
    let top;
    if (this.isNarrow) {
      if (name === "portrait") {
        // In a conversation the portrait makes room for the answer.
        // Before one it ends where the name begins.
        const room = this.talking ? H * 0.45 : Math.min(H * 0.56, this.textTop() + 4);
        scale = Math.min((W * 1.02) / shape.width, room / shape.height);
        top = -6;
      } else {
        scale = (W * 0.94) / shape.width;
        top = H * 0.23 - (shape.height * scale) / 2;
      }
      left = (W - shape.width * scale) / 2;
    } else {
      const room = W - this.edge - 16;
      if (name === "portrait") {
        scale = Math.min(H / shape.height, room / shape.width);
        top = H - shape.height * scale;
        left = Math.max(W * 0.7 - (shape.width * scale) / 2, this.edge + 16);
      } else {
        scale = Math.min((W * 0.52) / shape.width, (H * 0.82) / shape.height, room / shape.width);
        top = H * 0.45 - (shape.height * scale) / 2;
        left = Math.min(W * 0.71 - (shape.width * scale) / 2, W - shape.width * scale);
        left = Math.max(left, this.edge + 16);
      }
    }
    const homes = new Float32Array(COUNT * 2);
    for (let i = 0; i < homes.length; i += 2) {
      homes[i] = left + shape.points[i] * scale;
      homes[i + 1] = top + shape.points[i + 1] * scale;
    }
    return homes;
  }

  /** Send the dots to a new arrangement. They leave one after another. */
  send(arrange, spread) {
    this.arrange = arrange;
    this.travel(arrange(0), spread);
  }

  travel(homes, spread) {
    if (this.nextHomes) {
      // Interrupted: every dot continues from where it was going.
      const elapsed = performance.now() - this.departure;
      for (let i = 0; i < COUNT; i++) {
        if (elapsed < order[i] * this.departureSpread) continue;
        this.homes[2 * i] = this.nextHomes[2 * i];
        this.homes[2 * i + 1] = this.nextHomes[2 * i + 1];
      }
      this.nextHomes = null;
    }
    if (this.calm) {
      this.homes = homes;
    } else {
      this.nextHomes = homes;
      this.departure = performance.now();
      this.departureSpread = spread;
    }
    this.place();
    this.dots.wake();
  }

  place() {
    const { homes, nextHomes, dots, timeline, progress, calm } = this;
    const { target } = dots;
    const elapsed = nextHomes ? performance.now() - this.departure : 0;
    const turn = Math.max(0, (progress - 0.26) / 1.85) * 1.5;
    const inTimeline = progress >= TIMELINE_OPENS;
    const step = { x: 0, y: 0 };
    for (let i = 0, j = 0; i < COUNT; i++, j += 2) {
      const from = nextHomes && elapsed >= order[i] * this.departureSpread ? nextHomes : homes;
      let x = from[j];
      let y = from[j + 1];
      const share = calm ? Number(inTimeline) : turn > 0 ? smooth(clamp(turn - order[i] * 0.5)) : 0;
      if (share > 0) {
        timeline.home(i, step);
        x += (step.x - x) * share;
        y += (step.y - y) * share;
      }
      target[j] = x;
      target[j + 1] = y;
    }
    if (nextHomes && elapsed > this.departureSpread) {
      this.homes = nextHomes;
      this.nextHomes = null;
    }
  }

  /* ---------- every frame ---------- */

  beforeFrame(seconds) {
    let changing = false;

    const warm = this.isAtRest() && this.progress < 0.66 ? 0 : 1;
    if (this.warmth !== warm) {
      this.warmth += (warm - this.warmth) * (this.calm ? 1 : 1 - Math.exp(-6 * seconds));
      if (Math.abs(warm - this.warmth) < 0.01) this.warmth = warm;
      this.paint();
      changing = true;
    }

    if (this.progress !== this.wantedProgress) {
      const gap = this.wantedProgress - this.progress;
      this.progress += gap * (this.calm ? 1 : 1 - Math.exp(-4.5 * seconds));
      if (Math.abs(this.wantedProgress - this.progress) < 0.003) {
        this.progress = this.wantedProgress;
      }
      this.updateProgress();
      changing = true;
    } else if (this.nextHomes) {
      this.place();
      changing = true;
    }
    return changing;
  }

  isAtRest() {
    return this.mode === "portrait" || (this.mode === "answer" && this.shown === "portrait");
  }

  updateProgress() {
    this.dots.speed = this.progress > 0 ? 2.2 : 1;
    this.timeline.scrollTo(this.progress, this.calm);
    this.place();
    this.updateOverlays();
  }

  updateOverlays() {
    const { progress } = this;
    this.events.classList.toggle("gone", progress < TIMELINE_OPENS);
    const layersOpen = this.mode === "apart" || this.mode === "asking";
    this.labels.root.classList.toggle("gone", progress > 0.33 || !layersOpen);
    this.onProgress(progress);
  }

  paint() {
    const accent = BROWN.map((from, i) => from + (FERN[i] - from) * this.warmth);
    [CREAM, accent, BROWN].forEach((colour, group) => {
      this.dots.colours.set(colour.map((channel) => channel / 255), group * 3);
    });
  }

  /* ---------- what the page asks for ---------- */

  scrollTo(progress) {
    this.wantedProgress = Math.max(0, progress);
    this.dots.wake();
  }

  backToTop() {
    this.wantedProgress = 0;
    if (this.progress === 0) return;
    this.progress = 0;
    this.updateProgress();
    this.dots.speed = 1;
  }

  setMode(mode) {
    this.mode = mode;
    this.updateOverlays();
  }

  label(name, text, unused = false) {
    this.labels[name].querySelector("span").textContent = text;
    this.labels[name].classList.toggle("unused", unused);
  }

  showPortrait() {
    this.stop();
    this.setMode("portrait");
    this.shown = "portrait";
    this.send(() => this.picture("portrait"), 300);
  }

  takeApart() {
    this.stop();
    this.dots.complete();
    this.label("router", "picks a source");
    this.label("documents", LAYER_NOTES.documents);
    this.label("github", LAYER_NOTES.github);
    this.setMode("apart");
    this.send(() => atRest(this.geometry), 300);
  }

  /* ---------- one question on its way ---------- */

  forget() {
    this.route = null; // unknown until the stream names it
    this.seen = new Set(); // sources read for this question
    this.active = new Set(); // sources being read right now
    this.toShow = new Set(); // sources the next step has to show
    this.hurry = false; // true once the answer is on the page
  }

  /** The question arrives at the router. */
  ask() {
    this.stop();
    this.dots.complete();
    this.forget();
    this.talking = true;
    this.setMode("asking");
    this.queue(() => {
      this.label("router", "reading the question");
      this.label("documents", LAYER_NOTES.documents);
      this.label("github", LAYER_NOTES.github);
      this.send((shift) => questionAtRouter(this.geometry, shift), 260);
    });
    this.stirring = setInterval(() => this.stir(), STIR_MS);
  }

  showRoute(route) {
    this.queue(() => {
      this.route = route;
      this.label("router", `route: ${route}`);
      if (route === "general" || route === "github") {
        this.label("documents", "not needed", true);
      }
      if (route === "general" || route === "profile") {
        this.label("github", "not needed", true);
      }
      this.send((shift) => inRoute(route)(this.geometry, shift), 420);
    });
  }

  /** The assistant may go back to a source, so this can run more than once. */
  showReading(kind) {
    if (!(kind in SHEETS)) return;
    this.seen.add(kind);
    this.active.add(kind);
    this.toShow.add(kind);
    this.queue(() => {
      const kinds = new Set([...this.toShow, ...this.active]);
      this.toShow.clear();
      this.sendToSources([...kinds]);
    }, "reading");
  }

  sendToSources(kinds) {
    for (const kind of kinds) this.label(kind, "reading");
    const arrange = readingSources(kinds, this.route);
    this.send((shift) => arrange(this.geometry, shift), 650);
  }

  showRead(kind) {
    if (!(kind in SHEETS)) return;
    this.active.delete(kind);
    this.queue(() => {
      if (!this.active.has(kind)) this.label(kind, "read");
    }, "read", 0);
  }

  /**
   * The answer is already on the page, so the dots only catch up. Without a
   * stream the sources are known now, but the route never is.
   */
  finish(pictureName, sources = []) {
    this.hurry = true;
    const missed = sources
      .map(({ kind }) => kind)
      .filter((kind) => kind in SHEETS && !this.seen.has(kind));
    if (missed.length) {
      missed.forEach((kind) => this.seen.add(kind));
      this.queue(() => {
        if (!this.route) {
          this.label("router", "picked a source");
          for (const kind of Object.keys(SHEETS)) {
            if (!this.seen.has(kind)) this.label(kind, "not used", true);
          }
        }
        this.sendToSources(missed);
      }, "sources");
    }
    this.queue(() => {
      clearInterval(this.stirring);
      this.shown = pictureName;
      this.setMode("answer");
      this.send(() => this.picture(pictureName), 380);
    });
  }

  /** Waiting dots keep moving, so a slow answer does not look stuck. */
  stir() {
    if (this.calm || document.hidden || this.nextHomes || this.progress > 2) return;
    this.travel(this.arrange((Math.random() * COUNT) | 0), 500);
  }

  /** Steps can arrive all at once; each one still gets a moment. */
  queue(run, name = "", hold = HOLD_MS) {
    // Two sources that start together are one step.
    if (name === "reading" && this.steps.some((step) => step.name === name)) return;
    this.steps.push({ run, name, hold });
    if (!this.resting) this.nextStep();
    else if (this.hurry) this.rest(HURRY_MS);
  }

  nextStep() {
    this.resting = null;
    const step = this.steps.shift();
    if (!step) return;
    step.run();
    if (step.hold && !this.calm) this.rest(this.hurry ? HURRY_MS : step.hold);
    else this.nextStep();
  }

  rest(ms) {
    const until = performance.now() + ms;
    if (this.resting && this.restUntil <= until) return;
    clearTimeout(this.resting);
    this.restUntil = until;
    this.resting = setTimeout(() => this.nextStep(), ms);
  }

  stop() {
    clearTimeout(this.resting);
    clearInterval(this.stirring);
    this.resting = null;
    this.steps = [];
  }
}
