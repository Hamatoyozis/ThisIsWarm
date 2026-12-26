/* The camera that walks around the model, always looking at one point of it. */

import { clamp } from './tools.js';

const LENS = 1 / Math.tan(0.24);
const NEAR = 1;
const FAR = 500;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];

export class Camera {
  angle = -0.3; // around the model
  height = 0.98; // above it, also an angle
  distance = 60;
  target = [0, 0, 0]; // the point that it looks at

  turn(x, y) {
    this.angle += x * 0.008;
    this.height = clamp(this.height + y * 0.006, 0.2, 1.54);
  }

  zoom(factor) {
    this.distance = clamp(this.distance * factor, 14, 150);
  }

  /** Works out the view for a picture of this size. Before draw() and project(). */
  aim(width, height) {
    this.screen = { width, height };
    const ratio = width / height;
    // on a narrow screen the camera stands farther away
    const distance = this.distance * Math.max(1, 1.2 / ratio);
    const [sinA, cosA] = [Math.sin(this.angle), Math.cos(this.angle)];
    const [sinH, cosH] = [Math.sin(this.height), Math.cos(this.height)];
    const back = [sinA * cosH, -cosA * cosH, sinH];
    const right = [cosA, sinA, 0];
    const up = cross(back, right);
    this.eye = back.map((x, i) => this.target[i] + x * distance);

    const depth = (NEAR + FAR) / (NEAR - FAR);
    const column = (i) => [(right[i] * LENS) / ratio, up[i] * LENS, back[i] * depth, -back[i]];
    const away = dot(back, this.eye);
    this.matrix = [
      ...column(0),
      ...column(1),
      ...column(2),
      (-dot(right, this.eye) * LENS) / ratio,
      -dot(up, this.eye) * LENS,
      -away * depth + (2 * NEAR * FAR) / (NEAR - FAR),
      away,
    ];
  }

  /** Where a point of the model is on the screen, in pixels. */
  project([x, y, z]) {
    const m = this.matrix;
    const row = (i) => m[i] * x + m[4 + i] * y + m[8 + i] * z + m[12 + i];
    const depth = row(3);
    return {
      x: ((row(0) / depth) * 0.5 + 0.5) * this.screen.width,
      y: (0.5 - (row(1) / depth) * 0.5) * this.screen.height,
    };
  }
}
