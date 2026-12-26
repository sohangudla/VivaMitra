// The 3D dots behind the start page.
import {
  BufferAttribute, BufferGeometry, Color, PerspectiveCamera, Points, Scene, ShaderMaterial, Vector2, Vector3, WebGLRenderer,
} from "three";
import vertexShader from "./points.vert";
import fragmentShader from "./points.frag";
import { letterDots, pageDots, tickDots, waveDots } from "./shapes.js";

const NIGHT = new Color("#0a0c15");

export function makeScene(canvas, firstLetter) {
  const phone = innerWidth < 760;
  const count = phone ? 9000 : 26000;
  const renderer = new WebGLRenderer({ canvas, alpha: true, antialias: false, powerPreference: "high-performance" });
  const camera = new PerspectiveCamera(45, 1, 0.1, 40);
  camera.position.z = 8;

  const dots = new BufferGeometry();
  const add = (name, values, size = 3) => dots.setAttribute(name, new BufferAttribute(values, size));
  add("position", waveDots(count));
  add("page", pageDots(count));
  add("letter", letterDots(firstLetter, count));
  add("tick", tickDots(count));
  add("english", letterDots("A", count));
  add("chance", Float32Array.from({ length: count * 4 }, Math.random), 4);

  const uniforms = {
    uTime: { value: 0 }, uStage: { value: 0 }, uNight: { value: 0 }, uIntro: { value: 0 },
    uPixels: { value: 1 }, uScale: { value: 1 }, uPlace: { value: new Vector2() }, uMouse: { value: new Vector3() },
  };
  const points = new Points(dots, new ShaderMaterial({ vertexShader, fragmentShader, uniforms, transparent: true, depthTest: false }));
  points.frustumCulled = false; // the shader moves the dots, so Three.js cannot know where they are
  const scene = new Scene();
  scene.add(points);

  function resize() {
    const ratio = Math.min(devicePixelRatio, phone ? 1.5 : 1.75);
    renderer.setPixelRatio(ratio);
    renderer.setSize(innerWidth, innerHeight, false);
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    uniforms.uPixels.value = innerHeight * ratio;
    // Beside the words on a laptop, above them on a phone
    const wide = innerWidth > 900;
    uniforms.uPlace.value.set(wide ? Math.min(2.5, camera.aspect * 1.45) : 0, wide ? 0 : 1.25);
    uniforms.uScale.value = wide ? 1 : Math.min(0.68, camera.aspect * 1.15);
  }
  resize();
  addEventListener("resize", resize);

  const pointer = { x: 0, y: 0, on: 0 };
  addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    pointer.x = (event.clientX / innerWidth * 2 - 1) * 3.31 * camera.aspect;
    pointer.y = (1 - event.clientY / innerHeight * 2) * 3.31;
    pointer.on = 1;
  }, { passive: true });
  document.documentElement.addEventListener("pointerleave", () => { pointer.on = 0; });

  return {
    uniforms,
    setLetter(letter) {
      dots.attributes.letter.copyArray(letterDots(letter, count)).needsUpdate = true;
    },
    draw(seconds) {
      const mouse = uniforms.uMouse.value;
      mouse.x += (pointer.x - mouse.x) * 0.12;
      mouse.y += (pointer.y - mouse.y) * 0.12;
      mouse.z += (pointer.on - mouse.z) * 0.08;
      camera.position.x = mouse.x * 0.05 * mouse.z;
      camera.lookAt(0, 0, 0);
      uniforms.uTime.value = seconds;
      renderer.setClearColor(NIGHT, uniforms.uNight.value);
      renderer.render(scene, camera);
    },
  };
}
