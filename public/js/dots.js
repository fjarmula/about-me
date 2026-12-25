// The dot engine: every dot is pulled towards its target and drawn with WebGL.
// It knows nothing about portraits or timelines, and it stops drawing as soon
// as nothing moves. Without WebGL it draws still pictures on a plain canvas.
import { ACCENT, ACCENT_START, COUNT, DARK, DARK_START, LIGHT, clamp, order } from "./random.js";

const VERTEX = `
attribute vec2 position;
attribute float group, birth;
uniform vec2 size;
uniform float dot, born;
uniform vec3 colours[3];
varying vec3 colour;
void main() {
  colour = group < .5 ? colours[0] : group < 1.5 ? colours[1] : colours[2];
  gl_Position = birth < born
    ? vec4(position.x / size.x * 2. - 1., 1. - position.y / size.y * 2., 0., 1.)
    : vec4(9.);
  gl_PointSize = dot;
}`;
const FRAGMENT = `
precision mediump float;
varying vec3 colour;
void main() { gl_FragColor = vec4(colour, 1.); }`;

const BIRTH_MS = 4200;
const POINTER_RADIUS = 70;
const AWAY = -1e4;

export class Dots {
  constructor(canvas, { calm }) {
    this.canvas = canvas;
    this.calm = calm;
    this.position = new Float32Array(COUNT * 2);
    this.target = new Float32Array(COUNT * 2);
    this.pace = Float32Array.from({ length: COUNT }, () => 6 + Math.random() * 7);
    this.colours = new Float32Array(9);
    this.born = 0; // share of dots that have appeared, 0 to 1
    this.speed = 1;
    this.pointer = { x: AWAY, y: AWAY };
    this.beforeFrame = () => false; // returns true while the scene still changes
    this.running = false;

    canvas.addEventListener("webglcontextlost", (event) => event.preventDefault());
    canvas.addEventListener("webglcontextrestored", () => {
      this.connect();
      this.wake();
    });
    this.connect();
  }

  connect() {
    const gl = this.canvas.getContext("webgl", { alpha: true });
    this.gl = gl;
    if (!gl) {
      this.flat = this.canvas.getContext("2d");
      this.calm = true; // too slow for movement
      return;
    }

    const program = gl.createProgram();
    for (const [type, source] of [
      [gl.VERTEX_SHADER, VERTEX],
      [gl.FRAGMENT_SHADER, FRAGMENT],
    ]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    gl.useProgram(program);

    const attribute = (name, data, width, usage) => {
      const buffer = gl.createBuffer();
      const location = gl.getAttribLocation(program, name);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, data, usage);
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, width, gl.FLOAT, false, 0, 0);
      return buffer;
    };
    const group = new Float32Array(COUNT)
      .fill(1, LIGHT, DARK_START)
      .fill(2, DARK_START);
    // Each colour appears at an even rate, not one colour after another.
    const birth = Float32Array.from({ length: COUNT }, (_, i) =>
      i < LIGHT
        ? i / LIGHT
        : i < DARK_START
          ? (i - LIGHT) / ACCENT
          : (i - DARK_START) / DARK,
    );
    attribute("group", group, 1, gl.STATIC_DRAW);
    attribute("birth", birth, 1, gl.STATIC_DRAW);
    this.buffer = attribute("position", this.position, 2, gl.DYNAMIC_DRAW);
    this.uniforms = Object.fromEntries(
      ["size", "dot", "born", "colours"].map((name) => [
        name,
        gl.getUniformLocation(program, name),
      ]),
    );
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
  }

  resize(dotSize) {
    const { clientWidth, clientHeight } = this.canvas;
    this.width = clientWidth;
    this.height = clientHeight;
    this.scale = Math.min(window.devicePixelRatio || 1, 2);
    this.dotSize = dotSize;
    this.canvas.width = clientWidth * this.scale;
    this.canvas.height = clientHeight * this.scale;
    this.gl?.viewport(0, 0, this.canvas.width, this.canvas.height);
  }

  /** Let the dots appear one by one, where they stand. */
  appear() {
    this.born = this.calm ? 1.01 : 0;
    this.birthStart = performance.now();
    this.wake();
  }

  /** Skip the rest of the first appearance. */
  complete() {
    this.born = 1.01;
  }

  settle() {
    this.position.set(this.target);
  }

  movePointer(x = AWAY, y = AWAY) {
    if (this.calm) return;
    this.pointer = { x, y };
    this.wake();
  }

  wake() {
    this.stillFrames = 0;
    if (this.running || !this.width) return;
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame((now) => this.step(now));
  }

  step(now) {
    const seconds = clamp((now - this.last) / 1000, 0, 0.05);
    this.last = now;
    if (this.born < 1) {
      this.born = Math.min(1.01, Math.max(0, (now - this.birthStart) / BIRTH_MS) ** 3.2);
    }
    const changing = this.beforeFrame(seconds);
    const movement = this.move(seconds);
    this.draw();

    const still = !changing && movement < 0.03 && this.born >= 1;
    this.stillFrames = still ? this.stillFrames + 1 : 0;
    if (this.stillFrames > 8) {
      this.running = false;
      return;
    }
    requestAnimationFrame((next) => this.step(next));
  }

  move(seconds) {
    const { position, target, pace, speed, calm } = this;
    const { x: px, y: py } = this.pointer;
    let largest = 0;
    for (let i = 0, j = 0; i < COUNT; i++, j += 2) {
      let tx = target[j];
      let ty = target[j + 1];
      const ax = tx - px;
      const ay = ty - py;
      const squared = ax * ax + ay * ay;
      if (squared < POINTER_RADIUS * POINTER_RADIUS) {
        const distance = Math.sqrt(squared) || 1;
        const push = (POINTER_RADIUS - distance) * 0.8 * order[i];
        tx += (ax / distance) * push;
        ty += (ay / distance) * push;
      }
      const ease = calm ? 1 : 1 - Math.exp(-pace[i] * speed * seconds);
      const dx = (tx - position[j]) * ease;
      const dy = (ty - position[j + 1]) * ease;
      position[j] += dx;
      position[j + 1] += dy;
      const moved = Math.abs(dx) + Math.abs(dy);
      if (moved > largest) largest = moved;
    }
    return largest;
  }

  draw() {
    const { gl, uniforms } = this;
    if (!gl) return this.drawFlat();
    if (gl.isContextLost()) return;
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(uniforms.size, this.width, this.height);
    gl.uniform1f(uniforms.dot, this.dotSize * this.scale);
    gl.uniform1f(uniforms.born, this.born);
    gl.uniform3fv(uniforms.colours, this.colours);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.position);
    gl.drawArrays(gl.POINTS, 0, COUNT);
  }

  drawFlat() {
    const { flat, position, colours, scale } = this;
    if (!flat) return;
    const size = this.dotSize * scale;
    flat.clearRect(0, 0, this.canvas.width, this.canvas.height);
    [0, ACCENT_START, DARK_START, COUNT].forEach((end, group, ends) => {
      if (!group) return;
      const colour = colours.subarray(group * 3 - 3, group * 3);
      flat.fillStyle = `rgb(${Array.from(colour, (channel) => Math.round(channel * 255))})`;
      for (let i = ends[group - 1]; i < end; i++) {
        const x = position[2 * i] * scale - size / 2;
        const y = position[2 * i + 1] * scale - size / 2;
        flat.fillRect(x, y, size, size);
      }
    });
  }
}
