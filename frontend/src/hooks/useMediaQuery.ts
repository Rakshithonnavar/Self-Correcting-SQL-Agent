import { useEffect, useState } from "react";

/**
 * Tracks whether a CSS media query currently matches, via the native
 * matchMedia API — not a resize listener recomputing on every pixel, and
 * not a layout-affecting measurement, so this costs nothing beyond one
 * event subscription per mount. Used to decide, in JS, whether the
 * schema/suggested-questions sidebar renders inline or inside the mobile
 * drawer (App.tsx) — the two are mutually exclusive, so this hook exists
 * to pick exactly one render target rather than rendering both and
 * hiding one with CSS (which would duplicate interactive elements and
 * their ids/aria wiring for no benefit).
 */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);

  useEffect(() => {
    const mediaQueryList = window.matchMedia(query);
    setMatches(mediaQueryList.matches);

    function handleChange(event: MediaQueryListEvent) {
      setMatches(event.matches);
    }

    mediaQueryList.addEventListener("change", handleChange);
    return () => mediaQueryList.removeEventListener("change", handleChange);
  }, [query]);

  return matches;
}
