// Shared class strings (spec §5: 44 px targets, tokens only). Keep them strings:
// the project composes Tailwind utilities, not a component library.
export const PRIVACY_URL = "https://github.com/sorensadrgit-art/RELAY/blob/main/docs/PRIVACY.md";
export const PANEL = "flex flex-col gap-4 rounded-xl bg-surface p-4 sm:p-5";
export const BUTTON =
  "inline-flex min-h-11 items-center justify-center rounded-lg bg-accent px-5 font-semibold text-background disabled:cursor-not-allowed disabled:bg-elevated disabled:text-muted";
export const BUTTON_SECONDARY =
  "inline-flex min-h-11 items-center justify-center rounded-lg border border-muted/40 px-4 font-medium disabled:cursor-not-allowed disabled:text-muted";
export const INPUT = "min-h-11 rounded-lg bg-elevated px-3 text-base placeholder:text-muted";
