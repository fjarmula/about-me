// Pictures the dots can form. A picture is a density for each of the three
// groups of dots; dots are drawn from it at random, so it stays grainy.
import { ACCENT, COUNT, DARK, DARK_START, LIGHT, ACCENT_START } from "./random.js";

const DISPLAY = "Portrait";
const MATHS = "STIX Shapes";

function sample(width, height, density, count) {
  const running = new Float64Array(width * height);
  let total = 0;
  for (let i = 0; i < running.length; i++) {
    total += Math.max(0, density(i % width, (i / width) | 0));
    running[i] = total;
  }

  // One dot from each equal share of the density keeps the tones even.
  const points = [];
  let cell = 0;
  for (let i = 0; i < count; i++) {
    const wanted = ((i + Math.random()) / count) * total;
    while (cell < running.length - 1 && running[cell] < wanted) cell++;
    points.push([
      (cell % width) + Math.random(),
      ((cell / width) | 0) + Math.random(),
    ]);
  }
  for (let i = count - 1; i > 0; i--) {
    const j = (Math.random() * (i + 1)) | 0;
    [points[i], points[j]] = [points[j], points[i]];
  }
  return points.flat();
}

function picture(width, height, light, accent, dark) {
  const points = new Float32Array(COUNT * 2);
  points.set(sample(width, height, light, LIGHT));
  points.set(sample(width, height, accent, ACCENT), ACCENT_START * 2);
  points.set(sample(width, height, dark, DARK), DARK_START * 2);
  return { width, height, points };
}

function pixels(width, height, paint) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  paint(context);
  return context.getImageData(0, 0, width, height).data;
}

/** The tone map is grey: 128 is empty, brighter is shirt, darker is hair and face. */
function portrait(image) {
  const { width, height } = image;
  const data = pixels(width, height, (context) => context.drawImage(image, 0, 0));
  const tone = (x, y) => (data[(y * width + x) * 4] - 128) / 127;
  // The face carries the likeness, so it gets more dots than its area.
  const weight = (x, y) => (y < 215 && x > 95 && x < 240 ? 2.1 : 1);
  const light = (x, y) => {
    const value = tone(x, y);
    return value > 0.05 ? value ** 1.25 * weight(x, y) : 0;
  };
  const dark = (x, y) => {
    const value = -tone(x, y);
    return value > 0.05 ? value ** 1.45 * weight(x, y) : 0;
  };
  return picture(width, height, light, dark, dark);
}

/** A word in the accent colour in front of interference fringes. */
function word(paint) {
  const width = 560;
  const height = 300;
  const data = pixels(width, height, (context) => {
    context.textAlign = "center";
    context.textBaseline = "middle";
    paint(context, width / 2, height / 2);
  });
  const ink = (x, y) => data[(y * width + x) * 4 + 3] / 255;
  const fringe = (sign) => (x, y) =>
    ink(x, y)
      ? 0
      : Math.exp(-(((x - 280) / 190) ** 2 + ((y - 150) / 75) ** 2)) *
        Math.max(0, sign * Math.cos(x / 7)) ** 2;
  return picture(width, height, fringe(1), ink, fringe(-1));
}

/** A 3d orbital: the two signs of the wave function in two colours. */
function orbital() {
  const size = 420;
  const wave = (x, y) => {
    const a = (x - size / 2) / 17;
    const b = (y - size / 2) / 17;
    return a * b * Math.exp(-Math.hypot(a, b) / 2.1);
  };
  const edge = (x, y) =>
    1.08 - Math.exp(-((Math.hypot(x - size / 2, y - size / 2) / 125) ** 4));
  return picture(
    size,
    size,
    (x, y) => Math.max(0, wave(x, y)) ** 2,
    (x, y) => Math.max(0, -wave(x, y)) ** 2,
    (x, y) => Math.abs(wave(x, y)) ** 0.9 * edge(x, y),
  );
}

const maths = (size) => `italic 700 ${size}px "${MATHS}", Georgia, serif`;

function cisco(context, x, y) {
  context.font = `900 200px "${DISPLAY}", sans-serif`;
  context.fillText("Cisco", x, y);
}

function higgsDecay(context, x, y) {
  context.font = maths(180);
  context.fillText("H", x - 175, y);
  context.fillText("ττ", x + 165, y);
  // Drawn, because the arrow in the font is too heavy at this size.
  context.lineWidth = 11;
  context.beginPath();
  context.moveTo(x - 88, y);
  context.lineTo(x + 54, y);
  context.moveTo(x + 24, y - 32);
  context.quadraticCurveTo(x + 36, y - 8, x + 62, y);
  context.quadraticCurveTo(x + 36, y + 8, x + 24, y + 32);
  context.stroke();
}

function psi(context, x, y) {
  context.font = maths(300);
  context.fillText("ψ", x, y);
}

const MAKERS = {
  cisco: () => word(cisco),
  higgs: () => word(higgsDecay),
  psi: () => word(psi),
  orbital,
};

export class Shapes {
  constructor(toneImage) {
    this.made = { portrait: portrait(toneImage) };
    // Canvas text does not load a font by itself.
    document.fonts?.load(`900 20px "${DISPLAY}"`, "Cisco");
    document.fonts?.load(`italic 700 20px "${MATHS}"`, "Hτψ");
  }

  get(name) {
    return (this.made[name] ??= MAKERS[name]());
  }
}

// A picture appears only when both the question and the answer are about it.
const TOPICS = [
  {
    name: "cisco",
    question: /\b(work|works|working|job|jobs|cisco|intern|internship|career|employer|company)\b/i,
    answer: /\bcisco\b/i,
  },
  {
    name: "psi",
    question: /(physic|quantum)[^]*(code|software|program)|(code|software|program)[^]*(physic|quantum)/i,
    answer: /physic|quantum/i,
  },
  {
    name: "higgs",
    question: /\b(build|built|project|projects|github|repo|repository|higgs|atlas|last|latest)\b/i,
    answer: /higgs/i,
  },
  {
    name: "orbital",
    question: /physic|quantum|relativity/i,
    answer: /physic|quantum|relativity/i,
  },
];

export const pictureFor = (question, answer) =>
  TOPICS.find((topic) => topic.question.test(question) && topic.answer.test(answer))
    ?.name ?? "portrait";
