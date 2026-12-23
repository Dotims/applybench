const PATHS = {
  play: "M6 4l10 6-10 6z",
  pause: "M6 4h3v12H6zM11 4h3v12h-3z",
  back: "M12.500 4.500L7 10l5.500 5.500",
  next: "M7.500 4.500L13 10l-5.500 5.500",
  cross: "M5 5l10 10M15 5L5 15",
  slash: "M14 5L6 15",
  tick: "M4.500 10.500l3.700 3.800L15.500 6",
  dot: "M10 10h.01",
};

const SOLID = new Set(["play", "pause"]);

/** Drawings that stand next to a word, so they say nothing to a screen reader. */
export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
      <path
        d={PATHS[name]}
        fill={SOLID.has(name) ? "currentColor" : "none"}
        stroke={SOLID.has(name) ? "none" : "currentColor"}
        strokeWidth={name === "dot" ? 5 : 2.2}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
