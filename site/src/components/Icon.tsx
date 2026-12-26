const PATHS = {
  play: "M5 3l12 7-12 7z",
  pause: "M5 3h3.5v14H5zM11.500 3H15v14h-3.500z",
  back: "M12.500 4.500L7 10l5.500 5.500",
  next: "M7.500 4.500L13 10l-5.500 5.500",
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
        strokeWidth="2.4"
        strokeLinecap="square"
      />
    </svg>
  );
}
