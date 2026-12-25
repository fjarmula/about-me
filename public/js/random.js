// Fixed random values for every dot. They are drawn once, so a dot keeps its
// character (its pace, its place in a crowd) through every shape.
export const LIGHT = 17000;
export const ACCENT = 12000;
export const DARK = 9000;
export const ACCENT_START = LIGHT;
export const DARK_START = LIGHT + ACCENT;
export const COUNT = LIGHT + ACCENT + DARK;

const uniform = () => Float32Array.from({ length: COUNT }, () => Math.random());

export const u = uniform();
export const v = uniform();
export const order = uniform();
export const band = Uint8Array.from({ length: COUNT }, () => Math.random() * 4);

/** Roughly normal, between -1.5 and 1.5. */
export const gaussian = () =>
  Math.random() + Math.random() + Math.random() - 1.5;

export const clamp = (value, low = 0, high = 1) =>
  Math.max(low, Math.min(high, value));

export const smooth = (q) => q * q * (3 - 2 * q);
