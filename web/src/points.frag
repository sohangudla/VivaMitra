// Runs for every pixel of a dot, and gives it a colour.
uniform float uNight; // 0 on the light page, 1 in the dark story

varying float vShade;
varying float vPick;

void main() {
  float edge = length(gl_PointCoord - 0.5);
  float dot_ = smoothstep(0.5, 0.32, edge);
  vec3 day = mix(vec3(0.17, 0.38, 0.89), vec3(0.50, 0.65, 1.0), step(0.45, vPick));
  vec3 night = mix(vec3(1.0), vec3(0.45, 0.62, 1.0), step(0.5, vPick));
  gl_FragColor = vec4(mix(day, night, uNight), dot_ * vShade * mix(0.9, 1.0, uNight));
}
