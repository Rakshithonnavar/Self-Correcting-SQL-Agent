import "@testing-library/jest-dom/vitest";

// jsdom doesn't implement matchMedia at all (not even a false-by-default
// stub), and useMediaQuery (src/hooks/useMediaQuery.ts) calls it
// unconditionally on mount — so without this, ANY test that renders a
// component using that hook (App, transitively) would throw before it
// could render anything. Defaults to "does not match"; a test that needs
// a specific breakpoint result overrides this with its own
// vi.spyOn(window, "matchMedia", ...).
if (!window.matchMedia) {
  window.matchMedia = (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
