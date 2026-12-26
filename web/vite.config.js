// Packs src/ into one file, static/story.js, which the page loads.
import { defineConfig } from "vite";
import glsl from "vite-plugin-glsl";

export default defineConfig({
  plugins: [glsl()],
  build: {
    outDir: "../static",
    emptyOutDir: false, // the rest of the page lives there too
    copyPublicDir: false,
    lib: { entry: "src/main.js", name: "story", formats: ["iife"], fileName: () => "story.js" },
  },
});
