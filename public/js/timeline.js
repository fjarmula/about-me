// The timeline is a light cone with "now" at its tip. Steps lie inside it, and
// the way between them is drawn as the page is scrolled.
import { ACCENT_START, COUNT, DARK_START, clamp, gaussian, smooth } from "./random.js";

const CONE_LENGTH = 1.25;
const CLOUD = 0.085; // how far the dots of a step ahead are spread

// The scroll is measured in screens, so that a step takes as long to pass
// however many there are.
const FIRST_STEP = 2.5; // where the path starts to grow
const PER_STEP = 0.54;
const AFTER_LAST = 0.33;
const EDGE = 13; // a little over the least room of 12 px, which rounding can eat

// A narrow screen has no room for names between the steps. The path swings in a
// narrow band left of the middle, and the names form one column beside it.
const BAND = -0.1; // the middle of the band
const SWING = 0.25; // what is left of the swing of a wide screen
const INSIDE = 0.6; // how close to the side of the cone a step may come
const COLUMN = 16; // from the band to the names

export class Timeline {
  constructor(list) {
    this.list = list;
    this.steps = [...list.querySelectorAll("li")].map((item) => ({
      item,
      tag: item.querySelector(".tag"),
      x: Number(item.dataset.x),
      time: Number(item.dataset.time),
      now: item.hasAttribute("data-now"),
      title: item.dataset.title,
      text: item.querySelector(".unseen").textContent.trim(),
      date: item.dataset.date,
    }));
    for (const step of this.steps) step.at = step.x; // where it is on this screen
    this.reached = 0; // how many steps the scroll has passed
    this.place = new Float32Array(COUNT * 2);
    this.arrival = new Float32Array(COUNT).fill(-1);
    this.spread = Float32Array.from({ length: COUNT * 2 }, gaussian);
    this.scatter();
  }

  /** How far the page scrolls. */
  get screens() {
    return FIRST_STEP + this.steps.length * PER_STEP + AFTER_LAST;
  }

  scatter() {
    const stops = [{ x: 0, time: 0 }, ...this.steps];
    for (let i = 0; i < COUNT; i++) {
      let time = Math.sqrt(Math.random()) * CONE_LENGTH;
      let x;
      if (i >= ACCENT_START && i < DARK_START) {
        if (i % 5 < 3) {
          const index = 1 + ((Math.random() * this.steps.length) | 0);
          const radius = stops[index].now ? 0.019 : 0.013;
          x = gaussian() * radius; // from the step; home() adds where that is
          time = stops[index].time + gaussian() * radius;
          this.arrival[i] = index;
        } else {
          const index = (Math.random() * this.steps.length) | 0;
          const share = Math.random();
          const [from, to] = [stops[index], stops[index + 1]];
          x = gaussian() * 0.003;
          time = from.time + (to.time - from.time) * share + gaussian() * 0.003;
          this.arrival[i] = index + share;
        }
      } else {
        x =
          i < ACCENT_START
            ? (Math.random() * 2 - 1) * time
            : (Math.random() < 0.5 ? -1 : 1) * time * (1 - Math.random() ** 3 * 0.07);
        if (i % 5 === 0) {
          // The future is the small cone above.
          time *= -0.35;
          x *= 0.35;
        }
      }
      this.place[2 * i] = x;
      this.place[2 * i + 1] = time;
    }
  }

  /**
   * textEdge is where the text column ends on a wide screen. safeLeft is the
   * notch area; the one on the right is already taken off the width.
   */
  resize(width, height, narrow, textEdge, safeLeft) {
    this.width = width;
    this.narrow = narrow;
    this.y = height * (narrow ? 0.1 : 0.13);
    this.clearLeft = Math.max(width * 0.4, textEdge + 16);
    const tiny = height <= 700;
    // On the smallest phones the caption starts higher, and dots must end above it.
    const smallest = narrow && height <= 600;
    this.clearBelow = height * (smallest ? 0.535 : tiny ? 0.57 : 0.63);
    if (narrow) {
      this.scale = Math.min(height * (smallest ? 0.42 : tiny ? 0.45 : 0.54), width);
      this.x = width * 0.5;
    } else {
      // The steps reach 0.3 to both sides; the rest is room for their names.
      this.scale = Math.min(height * 0.84, (width - this.clearLeft) / 0.75);
      this.x = Math.max(width * 0.68, this.clearLeft + this.scale * 0.31);
    }
    // The cone reaches the bottom of the screen at every scale.
    this.stretch = Math.max(1, (height * 1.05) / (this.scale * CONE_LENGTH));

    if (narrow) this.column(width, safeLeft);
    else this.sides(width, textEdge, safeLeft);
  }

  /** Wide screens: every name goes beside its step, on the side with room. */
  sides(width, textEdge, safeLeft) {
    const min = Math.max(textEdge, safeLeft) + EDGE;
    const max = width - EDGE;
    for (const step of this.steps) {
      step.at = step.x;
      const x = this.x + step.at * this.scale;
      this.moveTo(step, x);
      const gap = step.now ? 24 : 14; // between a step and its name, as in the stylesheet
      const room = step.tag.offsetWidth + gap;
      const fitsLeft = x - room >= min;
      const fitsRight = x + room <= max;
      const prefersLeft = step.item.dataset.side === "left";
      const toLeft = prefersLeft ? fitsLeft || !fitsRight : !fitsRight && fitsLeft;
      step.item.classList.toggle("to-left", toLeft);
      // Where neither side has the room, the name moves in from the edge.
      const over = toLeft ? min - (x - room) : x + room - max;
      step.tag.style.translate = over > 0 ? `${toLeft ? over : -over}px` : "";
    }
  }

  /** Narrow screens: the path in a band, the names in a column on its right. */
  column(width, safeLeft) {
    for (const step of this.steps) {
      step.item.classList.remove("to-left");
      step.at = Math.max(BAND + step.x * SWING, -step.time * INSIDE);
    }
    const end = Math.max(...this.steps.map((step) => step.at)) * this.scale;
    const widest = Math.max(...this.steps.map((step) => step.tag.offsetWidth));
    let column = this.x + end + COLUMN;
    // The longest name has to fit, so the whole timeline may move left.
    const shift = Math.max(0, column + widest - (width - EDGE));
    column = Math.max(column - shift, safeLeft + EDGE);
    for (const step of this.steps) {
      step.at -= shift / this.scale;
      const x = this.x + step.at * this.scale;
      this.moveTo(step, x);
      const gap = step.now ? 24 : 14;
      step.tag.style.translate = `${column - x - gap}px`;
    }
  }

  moveTo(step, x) {
    const y = this.y + step.time * this.scale;
    step.item.style.transform = `translate(${x}px, ${y}px)`;
  }

  /** Where a place along the path is, from 0 at the tip to the last step. */
  across(arrival) {
    const index = Math.floor(arrival);
    const from = index ? this.steps[index - 1].at : 0;
    const to = this.steps[index]?.at ?? from;
    return from + (to - from) * (arrival - index);
  }

  /** The scroll rests at each step before it moves on to the next. */
  scrollTo(screens, calm) {
    const count = this.steps.length;
    const position = clamp((screens - FIRST_STEP) / (count * PER_STEP)) * count;
    const whole = Math.floor(position);
    const share = smooth(Math.min(1, (position - whole) / 0.55));
    this.reached = Math.min(count, whole + (calm ? Math.round(share) : share));
    this.steps.forEach((step, index) => {
      const ahead = clamp(index + 1 - this.reached);
      const style = step.tag.style;
      style.filter = ahead < 0.02 ? "none" : `blur(${(ahead * 4).toFixed(1)}px)`;
      style.opacity = (1 - 0.3 * ahead).toFixed(2);
      style.background = ahead > 0.3 ? "transparent" : "";
    });
  }

  /** Where dot i lies on the screen. */
  home(i, out) {
    let x = this.place[2 * i];
    let time = this.place[2 * i + 1];
    const arrival = this.arrival[i];
    if (arrival < 0) {
      x *= this.stretch;
      time *= this.stretch;
    } else {
      x += this.across(arrival);
      if (arrival > this.reached) {
        const cloud = smooth(Math.min(1, arrival - this.reached)) * CLOUD;
        x += this.spread[2 * i] * cloud;
        time += this.spread[2 * i + 1] * cloud;
      }
    }
    out.x = this.x + x * this.scale;
    out.y = this.y + time * this.scale;
    if (arrival < 0) {
      // The cone never runs behind the text.
      if (this.narrow) {
        if (out.y > this.clearBelow) out.x += 2 * this.width * (x < 0 ? -1 : 1);
      } else if (out.x < this.clearLeft) {
        out.x = 2 * this.x - out.x;
      }
    }
  }

  caption() {
    if (this.reached < 0.9) {
      return {
        title: "Now",
        text: "Keep scrolling. Each step comes into focus.",
        date: "",
      };
    }
    const index = Math.min(this.steps.length, Math.floor(this.reached + 0.1));
    return this.steps[index - 1];
  }
}
