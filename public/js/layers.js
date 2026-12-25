// The assistant taken apart: three tilted sheets for the router, the documents
// and GitHub. Each function returns a place for every dot.
import { ACCENT_START, COUNT, DARK_START, band, u, v } from "./random.js";

export const ROUTES = ["general", "profile", "github", "combined"];
export const SHEETS = { documents: 1, github: 2 };

/** On a wide screen textEdge is where the text column ends. */
export function layerGeometry(width, height, { narrow, short, textEdge }) {
  if (narrow) {
    const x = width * 0.35;
    const halfWidth = width * 0.31;
    const halfHeight = height * 0.052;
    const y = [0.09, 0.23, 0.37].map((share) => height * share);
    return {
      x,
      y,
      halfWidth,
      halfHeight,
      question: { x: x - halfWidth * 0.75, y: y[0] - halfHeight * 0.75, radius: 20 },
    };
  }
  const labelRoom = short ? 150 : 175;
  const left = textEdge + 16;
  const halfWidth = Math.min(
    width * 0.2,
    height * 0.36,
    (width - labelRoom - left) / 2,
  );
  const halfHeight = Math.min(height * 0.105, halfWidth * 0.36);
  const x = Math.min(
    Math.max(width * 0.67, left + halfWidth),
    width - labelRoom - halfWidth,
  );
  const y = (short ? [0.16, 0.44, 0.72] : [0.17, 0.47, 0.77]).map((share) => height * share);
  const radius = halfWidth * 0.2;
  return {
    x,
    y,
    halfWidth,
    halfHeight,
    question: {
      x: Math.max(x - halfWidth * 1.02, left + radius),
      y: y[0] - halfHeight * 0.55,
      radius,
    },
  };
}

/** A point on a sheet; a and b run from 0 to 1 along its two sides. */
const point = (geometry, sheet, a, b) => [
  geometry.x + (a - b) * geometry.halfWidth,
  geometry.y[sheet] + (a + b - 1) * geometry.halfHeight,
];

const inRow = (geometry, sheet, row, a, b) =>
  point(geometry, sheet, 0.04 + a * 0.92, (row + 0.14 + b * 0.72) / 4);

function onOutline(geometry, sheet, i) {
  const along = u[i];
  return [
    () => point(geometry, sheet, along, 0),
    () => point(geometry, sheet, 1, along),
    () => point(geometry, sheet, along, 1),
    () => point(geometry, sheet, 0, along),
  ][i % 4]();
}

function layers(accent, used = []) {
  return (geometry, shift = 0) => {
    const homes = new Float32Array(COUNT * 2);
    for (let i = 0; i < COUNT; i++) {
      let home;
      if (i < ACCENT_START) {
        let sheet = i % 3;
        // The light gathers on the source that is being read.
        if (used.length && sheet && !used.includes(sheet) && v[(i + 7) % COUNT] < 0.75) {
          sheet = used[0];
        }
        home = inRow(geometry, sheet, band[i], u[i], v[i]);
      } else if (i >= DARK_START) {
        home = onOutline(geometry, i % 3, i);
      } else {
        // A shift gives the moving dots new places in the same area.
        const j = (i + shift) % COUNT;
        home = accent(geometry, i, u[j], v[j], j);
      }
      homes[2 * i] = home[0];
      homes[2 * i + 1] = home[1];
    }
    return homes;
  };
}

/** Nothing is asked: the outlines and the links between the sheets. */
export const atRest = layers((geometry, i) => {
  if (i % 2) return onOutline(geometry, (i >> 1) % 3, i);
  const corner = [
    [0, 1],
    [1, 0],
    [1, 1],
  ][(i >> 1) % 3];
  const [x, y] = point(geometry, 0, ...corner);
  return [
    x + (v[i] - 0.5) * 2,
    y + u[i] * (geometry.y[2] - geometry.y[0]),
  ];
});

/** The question waits at the edge of the router. */
export const questionAtRouter = layers((geometry, i, a, b) => {
  const { radius, x, y } = geometry.question;
  const distance = Math.sqrt(b) * radius;
  const angle = a * Math.PI * 2;
  return [
    x + Math.cos(angle) * distance,
    y + Math.sin(angle) * distance,
  ];
});

/** The router has decided: the question sits in the row of its route. */
export const inRoute = (route) =>
  layers((geometry, i, a, b) => inRow(geometry, 0, ROUTES.indexOf(route), a, b));

/** The question reads one or two sources. The route may be unknown. */
export function readingSources(kinds, route) {
  const used = kinds.map((kind) => SHEETS[kind]);
  const start = route ? (ROUTES.indexOf(route) + 0.5) / 4 : 0.5;
  return layers((geometry, i, a, b, j) => {
    const sheet = used[i % used.length];
    const isLink = ((i / used.length) | 0) % 8 === 0;
    if (!isLink) return inRow(geometry, sheet, band[j], a, b);
    const from = point(geometry, 0, 0.5, start);
    const to = point(geometry, sheet, 0.5, 0.5);
    return [
      from[0] + (to[0] - from[0]) * b + (a - 0.5) * 5,
      from[1] + (to[1] - from[1]) * b,
    ];
  }, used);
}
