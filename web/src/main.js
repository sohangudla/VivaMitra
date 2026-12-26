// The moving start page: Three.js draws the dots, GSAP ties them to the scroll,
// and Lenis makes the scroll smooth. Without WebGL, or if the visitor asked for
// less motion, none of this starts and the plain page is shown.
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { makeScene } from "./scene.js";

gsap.registerPlugin(ScrollTrigger);

const LETTERS = { "te-IN": "అ", "hi-IN": "अ", "ta-IN": "அ", "kn-IN": "ಅ", "ml-IN": "അ", "mr-IN": "अ", "bn-IN": "অ" };
const chosen = () => LETTERS[document.querySelector("[name=language]:checked").value];
const start = document.getElementById("startBox");
const canvas = document.getElementById("scene");

function run() {
  const scene = makeScene(canvas, chosen());
  const dots = scene.uniforms;
  const root = document.documentElement;
  root.classList.add("moving"); // style.css lays out the scroll story only now
  document.getElementById("languages").addEventListener("change", () => scene.setLetter(chosen()));

  gsap.to(dots.uIntro, { value: 1, duration: 2.2, ease: "power3.out" });

  gsap.context(() => {
    // The headline drifts back as you leave it, and the notes window tilts up to meet you
    gsap.to(".hero h2", { yPercent: -18, scale: 0.94, ease: "none", scrollTrigger: { trigger: ".hero", start: "top top", end: "bottom top", scrub: true } });
    gsap.fromTo("#drop", { rotateX: 16, scale: 0.95, transformPerspective: 1400, transformOrigin: "50% 0%" },
      { rotateX: 0, scale: 1, ease: "none", scrollTrigger: { trigger: "#drop", start: "top 100%", end: "top 45%", scrub: 0.6 } });

    // Into the night: the wave becomes a page of notes
    gsap.timeline({ defaults: { ease: "none" }, scrollTrigger: { trigger: "#how", start: "top 60%", end: "top top", scrub: 0.8 } })
      .to(dots.uNight, { value: 1, duration: 0.6 }, 0)
      .to(dots.uStage, { value: 1, duration: 1 }, 0);

    // One long timeline for the four steps
    const steps = gsap.utils.toArray("#how li");
    const story = gsap.timeline({ defaults: { ease: "power2.inOut" }, scrollTrigger: { trigger: "#how", start: "top top", end: "bottom bottom", scrub: 0.8 } });
    steps.forEach((step, i) => {
      const words = step.querySelectorAll("b, span, a");
      if (i) {
        story.to(dots.uStage, { value: i + 1, duration: 1.1, immediateRender: false }, i * 2 - 0.75);
        story.fromTo(words, { autoAlpha: 0, y: 70, filter: "blur(10px)" }, { autoAlpha: 1, y: 0, filter: "blur(0px)", duration: 0.6, stagger: 0.1, ease: "power3.out" }, i * 2 - 0.25);
      }
      if (i < steps.length - 1) story.to(words, { autoAlpha: 0, y: -70, filter: "blur(10px)", duration: 0.5, stagger: 0.06, ease: "power2.in" }, i * 2 + 1.1);
    });
    story.to("#storyBar", { scaleX: 1, ease: "none", duration: steps.length * 2 }, 0);
  }, start);

  // The dots and the smooth scroll run only while the start page is on screen
  let lenis = null;
  const tick = (seconds) => {
    lenis.raf(seconds * 1000);
    scene.draw(seconds);
    root.classList.toggle("night", dots.uNight.value > 0.5); // light text in the header
  };
  function wake() {
    if (lenis || start.hidden) return;
    canvas.hidden = false;
    lenis = new Lenis({ lerp: 0.11, anchors: true, prevent: (node) => node.tagName === "TEXTAREA" });
    lenis.on("scroll", ScrollTrigger.update);
    ScrollTrigger.refresh();
    gsap.ticker.add(tick);
  }
  function rest() {
    if (!lenis) return;
    gsap.ticker.remove(tick);
    lenis.destroy();
    lenis = null;
    canvas.hidden = true;
    root.classList.remove("night");
  }
  gsap.ticker.lagSmoothing(0);
  new MutationObserver(() => (start.hidden ? rest() : wake())).observe(start, { attributes: true, attributeFilter: ["hidden"] });
  wake();
}

if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  // Wait for the fonts, because the letters are drawn from them
  document.fonts.load('600 100px "Geist"').catch(() => {}).then(() => {
    try {
      run();
    } catch (error) {
      console.warn("The 3D scene could not start, so the plain page is shown.", error);
      document.documentElement.classList.remove("moving");
      canvas.hidden = true;
    }
  });
}
