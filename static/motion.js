// The movement that needs JavaScript. The rest is in style.css.

// Change what is on screen with one smooth fade from old to new.
// Browsers that cannot do this simply change at once.
async function changeScreen(update) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calm || !document.startViewTransition) return update();
  const change = document.startViewTransition(update);
  change.ready.catch(() => {}); // the fade was skipped, but the screen still changes
  change.finished.catch(() => {});
  await change.updateCallbackDone;
}

// Show how loud the student is. Returns a function that stops it.
function showWave(stream, wave) {
  wave.replaceChildren(...Array.from({ length: 24 }, () => document.createElement("i")));
  wave.hidden = false;
  let context;
  let running = true;
  try {
    context = new AudioContext();
    const listener = context.createAnalyser();
    listener.fftSize = 128;
    context.createMediaStreamSource(stream).connect(listener);
    const levels = new Uint8Array(listener.frequencyBinCount);
    requestAnimationFrame(function step() {
      if (!running) return;
      listener.getByteFrequencyData(levels);
      [...wave.children].forEach((bar, i) => { bar.style.transform = `scaleY(${0.1 + levels[i + 1] / 290})`; });
      requestAnimationFrame(step);
    });
  } catch {} // the wave is only a help, so recording goes on without it
  return () => {
    running = false;
    wave.hidden = true;
    if (context) context.close().catch(() => {});
  };
}
