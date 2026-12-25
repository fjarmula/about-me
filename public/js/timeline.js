// The timeline is a light cone with "now" at its tip. Steps lie inside it, and
// the way between them is drawn as the page is scrolled.
import { ACCENT_START, COUNT, DARK_START, clamp, gaussian, smooth } from "./random.js";

const CONE_LENGTH = 1.25;
const CLOUD = 0.085; // how far the dots of a step ahead are spread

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
    this.reached = 0; // how many steps the scroll has passed
    this.place = new Float32Array(COUNT * 2);
    this.arrival = new Float32Array(COUNT).fill(-1);
    this.spread = Float32Array.from({ length: COUNT * 2 }, gaussian);
    this.scatter();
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
          x = stops[index].x + gaussian() * radius;
          time = stops[index].time + gaussian() * radius;
          this.arrival[i] = index;
        } else {
          const index = (Math.random() * this.steps.length) | 0;
          const share = Math.random();
          const [from, to] = [stops[index], stops[index + 1]];
          x = from.x + (to.x - from.x) * share + gaussian() * 0.003;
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

  /** textEdge is where the text column ends on a wide screen. */
  resize(width, height, narrow, textEdge) {
    this.width = width;
    this.narrow = narrow;
    this.left = narrow ? 0 : textEdge;
    this.y = height * (narrow ? 0.1 : 0.13);
    this.clearLeft = Math.max(width * 0.4, textEdge + 16);
    const tiny = height < 600;
    this.clearBelow = height * (tiny ? 0.57 : 0.63);
    if (narrow) {
      this.scale = Math.min(height * (tiny ? 0.45 : 0.54), width);
      // The longest names are on the right.
      this.x = width * (width < 340 ? 0.41 : 0.5);
    } else {
      // The steps reach 0.3 to both sides; the rest is room for their names.
      this.scale = Math.min(height * 0.84, (width - this.clearLeft) / 0.75);
      this.x = Math.max(width * 0.68, this.clearLeft + this.scale * 0.31);
    }
    // The cone reaches the bottom of the screen at every scale.
    this.stretch = Math.max(1, (height * 1.05) / (this.scale * CONE_LENGTH));

    for (const step of this.steps) {
      const x = this.x + step.x * this.scale;
      const y = this.y + step.time * this.scale;
      step.item.style.transform = `translate(${x}px, ${y}px)`;
      const room = step.tag.offsetWidth + 18;
      const fitsLeft = x - room > this.left;
      const fitsRight = x + room < width;
      const prefersLeft = step.item.dataset.side === "left";
      step.item.classList.toggle(
        "to-left",
        prefersLeft ? fitsLeft || !fitsRight : !fitsRight && fitsLeft,
      );
    }
  }

  /** The scroll rests at each step before it moves on to the next. */
  scrollTo(progress, calm) {
    const count = this.steps.length;
    const position = clamp((progress - 0.38) / 0.57) * count;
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
    } else if (arrival > this.reached) {
      const cloud = smooth(Math.min(1, arrival - this.reached)) * CLOUD;
      x += this.spread[2 * i] * cloud;
      time += this.spread[2 * i + 1] * cloud;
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
