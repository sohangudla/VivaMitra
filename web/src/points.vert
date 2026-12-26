// Runs once for every dot, on the graphics card, and decides where it goes.
attribute vec3 page;    // where this dot sits in each shape
attribute vec3 letter;
attribute vec3 tick;
attribute vec3 english;
attribute vec4 chance;  // four random numbers, so no two dots move alike

uniform float uTime;
uniform float uStage;   // 0 wave, 1 page, 2 your letter, 3 tick, 4 the letter A
uniform float uPixels;  // screen height in pixels
uniform float uIntro;
uniform vec2 uPlace;    // where the shapes stand
uniform float uScale;
uniform vec3 uMouse;

varying float vShade;
varying float vPick;

// How far this dot has travelled towards a shape. Some dots leave earlier.
float reach(float stage) {
  float t = clamp((uStage - stage + 1.0) * 1.5 - chance.x * 0.5, 0.0, 1.0);
  return t * t * (3.0 - 2.0 * t);
}

void main() {
  // The wave: a sea of dots, moved like a voice
  vec3 wave = position;
  wave.y += sin(wave.x * 0.75 + uTime * 0.8) * 0.5
          + sin(wave.x * 1.9 - uTime * 1.25 + wave.z) * 0.16
          + sin(wave.z * 1.3 + uTime * 0.6) * 0.26;
  wave.y -= (1.0 - uIntro) * (2.0 + chance.y * 4.0);

  float a = reach(1.0), b = reach(2.0), c = reach(3.0), d = reach(4.0);
  vec3 shape = mix(mix(mix(page, letter, b), tick, c), english, d);

  // Your letter ripples like speech
  float speaking = b * (1.0 - c);
  shape.z += sin(length(letter.xy) * 5.0 - uTime * 5.0) * 0.28 * speaking;
  shape.xy += normalize(letter.xy + 0.001) * sin(length(letter.xy) * 5.0 - uTime * 5.0) * 0.045 * speaking;

  // A slow turn, so the shape has depth
  float turn = sin(uTime * 0.45) * 0.28;
  shape.xz = mat2(cos(turn), -sin(turn), sin(turn), cos(turn)) * shape.xz;
  shape = shape * uScale + vec3(uPlace, 0.0);

  vec3 spot = mix(wave, shape, a);

  // While flying between shapes, dots swirl instead of going straight
  float flying = 4.0 * (a * (1.0 - a) + b * (1.0 - b) + c * (1.0 - c) + d * (1.0 - d));
  float angle = chance.y * 6.283 + uTime * 0.5 + flying * 2.5;
  spot += vec3(cos(angle), sin(angle), sin(angle * 1.7)) * flying * (0.25 + chance.z * 1.15);

  // Dots move away from the pointer
  vec2 away = spot.xy - uMouse.xy;
  float near = exp(-dot(away, away) * 1.6) * uMouse.z;
  spot.xy += normalize(away + 0.0001) * near * 0.55;
  spot.z += near * 0.7;

  vec4 view = modelViewMatrix * vec4(spot, 1.0);
  gl_Position = projectionMatrix * view;
  gl_PointSize = uPixels * mix(0.03, 0.02, a) * (0.45 + chance.w * 0.75) / -view.z;

  vShade = mix(smoothstep(-15.5, -8.0, view.z) * uIntro, 0.75 + shape.z * 0.35, a) * (0.55 + 0.45 * chance.z);
  vPick = chance.y;
}
