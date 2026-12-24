import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { toHaveNoViolations } from "jest-axe";
import { afterEach, expect } from "vitest";

expect.extend(toHaveNoViolations);
afterEach(cleanup); // no globals, so Testing Library does not clean up on its own

// jsdom 31 answers "light" to prefers-color-scheme; the suite tests the spec's dark default.
Object.defineProperty(window, "matchMedia", {
  value: (query: string) => ({ matches: query.includes("dark") }) as MediaQueryList,
  configurable: true,
  writable: true,
});

declare module "vitest" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- must mirror vitest's own parameters
  interface Matchers<R extends void | Promise<void> = void | Promise<void>, T = unknown> {
    toHaveNoViolations(): R;
  }
}
