import { prefersReducedMotion } from "../core/prefs.js";

/** Bind decorative canvases to the view lifetime and shared appearance preferences. */
export function mountArtwork(canvas, mount, options) {
  const root = document.documentElement;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const touch = matchMedia("(hover: none), (pointer: coarse)");
  const shouldReduce = () => motion.matches || touch.matches || prefersReducedMotion();
  let reduced = shouldReduce();
  let disposed = false;
  const artwork = mount(canvas, { ...options, reduced });
  const sync = () => {
    const next = shouldReduce();
    if (next !== reduced) {
      reduced = next;
      artwork.setReduced(reduced);
    }
    artwork.refresh();
  };
  const preferences = new MutationObserver(sync);
  preferences.observe(root, { attributes: true, attributeFilter: ["data-theme", "data-motion", "data-text"] });
  motion.addEventListener("change", sync);
  touch.addEventListener("change", sync);
  document.fonts.ready.then(() => { if (!disposed) artwork.refresh(); });
  return () => {
    disposed = true;
    artwork.destroy();
    preferences.disconnect();
    motion.removeEventListener("change", sync);
    touch.removeEventListener("change", sync);
  };
}
