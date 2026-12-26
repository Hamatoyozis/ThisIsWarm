/* What the graphics card does for every point of the model. The colours and the shadows were made
   in Blender (model/*.py). Here come only the reflections, the glow of the sensors and the thermal
   view. */

/** The most sensors that the shader can show at once. */
export const MAX_SENSORS = 24;
export const MAX_CORES = 10;

export const BODY_VERTEX = `
layout(location = 0) in vec3 position;
layout(location = 1) in uvec2 partAndPicture;
layout(location = 2) in vec3 normal;
layout(location = 3) in float gloss;
layout(location = 4) in vec2 place;
uniform mat4 view;
uniform float scale;
out vec3 point, facing;
out vec2 uv;
out float shine;
flat out uvec2 part;

void main() {
  point = position * scale;
  facing = normal;
  uv = vec2(place.x, 1.0 - place.y);
  shine = gloss;
  part = partAndPicture;
  gl_Position = view * vec4(point, 1);
}`;

export const BODY_FRAGMENT = `
in vec3 point, facing;
in vec2 uv;
in float shine;
flat in uvec2 part; // x: the number of the part, from 10 on a core. y: the picture for its colour

uniform sampler2D board, parts; // the two pictures from Blender
uniform sampler2D scaleOfHeat;  // the colours of the theme, from cold to hot
uniform vec2 range;             // the coldest temperature of the scale, and how many degrees it has
uniform vec3 eye, rim;          // where the viewer is, and the colour of the light along the edges

uniform int count;                    // the sensors:
uniform vec4 spot[${MAX_SENSORS}];    // where one stands, and how far its glow goes
uniform vec4 glow[${MAX_SENSORS}];    // its colour and its strength
uniform float degrees[${MAX_SENSORS}];
uniform float side[${MAX_SENSORS}];   // the part it is on, 0 is the board
uniform vec4 core[${MAX_CORES}];
uniform float coreDegrees[${MAX_CORES}];
uniform float cold;  // the temperature far from every sensor
uniform float sweep; // from 0, the normal view, to 1, the thermal view
out vec4 result;

vec3 heatColor(float t) {
  float at = clamp((t - range.x) / range.y, 0.0, 1.0);
  return pow(texture(scaleOfHeat, vec2(at * 0.996 + 0.002, 0.5)).rgb, vec3(2.2));
}

float lamp(vec3 ray, vec3 to, float size) {
  return smoothstep(size, size + 0.09, dot(ray, normalize(to)));
}

/* Metal reflects a studio: a wide lamp above, one at each side, and a dark floor. */
float studio(vec3 ray) {
  return 0.22 + 0.5 * smoothstep(-0.2, 0.9, ray.z)
    + 1.5 * lamp(ray, vec3(-0.5, 0.55, 0.75), 0.8)
    + 0.9 * lamp(ray, vec3(0.85, -0.1, 0.55), 0.86);
}

void main() {
  vec3 color = pow(part.y == 0u ? texture(board, uv).rgb : texture(parts, uv).rgb, vec3(2.2)) * 1.8;
  float painted = dot(color, vec3(0.33));
  vec3 n = normalize(facing), toEye = normalize(eye - point), light = normalize(vec3(-33, 33, 42));
  float edge = pow(1.0 - max(dot(n, toEye), 0.0), 3.0);
  bool isCore = part.x >= 10u;

  // the line between the two views passes over the board like a scanner
  float along = (point.x * 0.9 - point.y * 0.35 + 30.0) / 60.0, line = sweep * 1.24 - 0.12;
  float thermal = 1.0 - smoothstep(line - 0.03, line + 0.03, along);

  if (thermal < 1.0) {
    if (isCore) {
      vec4 own = core[part.x - 10u];
      color = mix(color, own.rgb * (0.6 + 0.55 * max(n.z, 0.0)), own.a);
    }
    float metal = smoothstep(0.6, 0.92, shine);
    color = mix(color, color * studio(reflect(-toEye, n)), metal * 0.85);
    float highlight = pow(max(dot(n, normalize(light + toEye)), 0.0), mix(10.0, 90.0, shine));
    color += vec3(1.0, 0.97, 0.95) * highlight * shine * (0.06 + min(painted * 2.4, 0.6));
    color += rim * edge * (0.07 + shine * 0.2);
    for (int i = 0; i < count; i++) {
      if (spot[i].w <= 0.0) continue;
      vec3 to = spot[i].xyz - point;
      float near = exp(-dot(to, to) / (spot[i].w * spot[i].w));
      float turned = 0.3 + 0.7 * max(dot(n, normalize(to + vec3(0, 0, 0.6))), 0.0);
      color += glow[i].rgb * glow[i].a * near * turned;
    }
  }

  if (thermal > 0.0) {
    // The reading at a sensor, and in between a blend by distance. It warms only its own part.
    float own = part.x == 1u || part.x == 2u || part.x == 3u || part.x == 6u ? float(part.x) : 0.0;
    float sum = 0.0, all = 0.0;
    for (int i = 0; i < count; i++) {
      if (side[i] != own) continue;
      vec3 to = spot[i].xyz - point;
      float far = dot(to, to) + 1.2, weight = 1.0 / (far * far);
      sum += degrees[i] * weight;
      all += weight;
    }
    float background = own == 0.0 ? 0.0011 : 0.0;
    float t = cold;
    if (isCore) t = coreDegrees[part.x - 10u];
    else if (all + background > 0.0) t = (sum + cold * background) / (all + background);
    // the shapes are pressed into the colours, as thermal cameras do
    float shape = isCore ? 0.98 : 0.5 + 0.62 * pow(clamp(painted, 0.0, 1.0), 0.42);
    float turned = 0.72 + 0.34 * max(dot(n, light), 0.0);
    color = mix(color, heatColor(t) * shape * turned * 1.25 + rim * 0.12 * edge, thermal);
  }

  if (sweep > 0.0 && sweep < 1.0) {
    color += vec3(0.6, 0.9, 1.0) * exp(-pow((along - line) / 0.012, 2.0));
  }
  result = vec4(pow(min(color, vec3(1)), vec3(1.0 / 2.2)), 1);
}`;

export const FLOOR_VERTEX = `
layout(location = 0) in vec2 corner;
uniform mat4 view;
out vec2 point;

void main() {
  point = corner * 64.0;
  gl_Position = view * vec4(point, -0.9, 1);
}`;

/** Soft shadows on the floor under every box. */
export const MAX_SHADOWS = 8;
export const FLOOR_FRAGMENT = `
in vec2 point;
uniform float strength;
uniform int count;
uniform vec4 box[${MAX_SHADOWS}]; // the middle, and half of the size
uniform float soft[${MAX_SHADOWS}];
out vec4 result;

float distanceTo(vec4 b) {
  vec2 q = abs(point - b.xy) - b.zw;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
}

void main() {
  float shadow = 0.0;
  for (int i = 0; i < count; i++) {
    shadow = max(shadow, 1.0 - smoothstep(-0.42 * soft[i], soft[i], distanceTo(box[i])));
  }
  result = vec4(0, 0, 0, shadow * strength);
}`;

/** Compiles a pair of shaders. Answers with the program and the places of its uniforms. */
export function compile(gl, vertex, fragment) {
  const program = gl.createProgram();
  const sources = [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ];
  for (const [type, source] of sources) {
    const shader = gl.createShader(type);
    const head = '#version 300 es\nprecision highp float;\nprecision highp int;\n';
    gl.shaderSource(shader, head + source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(shader));
    }
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  const uniforms = {};
  for (let i = 0; i < gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS); i++) {
    const name = gl.getActiveUniform(program, i).name.replace('[0]', '');
    uniforms[name] = gl.getUniformLocation(program, name);
  }
  return { program, uniforms };
}
