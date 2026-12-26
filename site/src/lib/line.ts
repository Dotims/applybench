/**
 * The line of the lie detector. A record goes in, one letter for each beat, and a path comes out.
 * Nothing in here is random or looks at a page, so a picture of the same record is always the same.
 */
export type Mood = "calm" | "jitter" | "flat" | "burst";

/** The letters that `applybench export` writes for a field. */
const MOODS: Record<string, Mood> = { r: "calm", w: "jitter", m: "flat", g: "flat", x: "burst" };

export const moodOf = (mark: string): Mood => MOODS[mark] ?? "flat";

/** A turn of the pen: when, how high from -1 to 1, and whether the way there was a straight dash. */
export interface Knot {
  at: number;
  y: number;
  sharp: boolean;
}

export interface Shape {
  seed?: number;
  /** Strokes in one burst. A narrow beat needs fewer. */
  strokes?: number;
  calm?: number;
  jitter?: number;
  /** How strong the pen reacts in each beat, from 0 to 1. Everywhere at full strength by default. */
  strength?: readonly number[];
  /** Whether the record goes on with its first beat after the last one. */
  loop?: boolean;
}

/** A number from 0 to 1 that is always the same for the same place. */
export function hash(place: number): number {
  const wave = Math.sin(place * 127.1 + 311.7) * 43758.5453;
  return wave - Math.floor(wave);
}

/** So many strokes fit into a beat of this width before they run into each other. */
export const strokesFor = (width: number): number =>
  Math.max(7, Math.min(27, Math.round(width / 5)));

function jitter(beat: number, seed: number, size: number): Knot[] {
  // An even number of turns, so that a calm wave can go on where this one ends.
  const count = 6 + 2 * Math.round(hash(beat * 3 + seed));
  return Array.from({ length: count }, (_, turn) => {
    const chance = hash(beat * 17 + turn * 5 + seed);
    const fade = Math.sin((Math.PI * (turn + 0.7)) / (count + 0.4)) ** 0.5;
    return {
      at: beat + (turn + 0.75 + (chance - 0.5) * 0.4) / (count + 0.5),
      y: (turn % 2 ? -1 : 1) * size * (0.5 + 0.5 * hash(beat * 29 + turn + seed)) * fade,
      sharp: false,
    };
  });
}

/** Fast up and slowly down again, the way a needle takes a shock. */
function burst(beat: number, seed: number, strokes: number, strength: number): Knot[] {
  const count = strokes + Math.round((hash(beat * 7 + seed) - 0.5) * strokes * 0.3);
  const peak = 0.16 + 0.3 * hash(beat * 11 + seed);
  const first = hash(beat * 13 + seed) < 0.5 ? 1 : -1;
  const turns = Array.from({ length: count - 1 }, (_, turn) => {
    const place = (turn + 1 + (hash(beat * 23 + turn + seed) - 0.5) * 0.35) / count;
    const shock = place < peak ? (place / peak) ** 0.7 : ((1 - place) / (1 - peak)) ** 0.85;
    const height = 0.34 + 0.66 * hash(beat * 31 + turn * 5 + seed);
    return { at: beat + place, y: (turn % 2 ? -first : first) * shock * height, sharp: true };
  });
  const top = Math.max(...turns.map(({ y }) => Math.abs(y)));
  const loud = strength * (0.86 + 0.14 * hash(beat * 41 + seed));
  return [
    { at: beat, y: 0, sharp: false },
    ...turns.map((it) => ({ ...it, y: (it.y / top) * loud })),
    { at: beat + 1, y: 0, sharp: true },
  ];
}

/** Every turn the pen makes while this record runs through once. */
export function knots(record: string, shape: Shape = {}): Knot[] {
  const { seed = 1, strokes = 13, calm = 0.14, jitter: size = 0.42, loop = false } = shape;
  const { strength = [] } = shape;
  const all = [...record].flatMap((mark, beat): Knot[] => {
    const mood = moodOf(mark);
    const strong = strength[beat] ?? 1;
    if (mood === "burst") return burst(beat, seed, strokes, strong);
    if (mood === "jitter") return jitter(beat, seed, size * strong);
    const high = mood === "calm" ? calm : 0;
    const [from, to] = mood === "calm" ? [0.25, 0.75] : [0.06, 0.94];
    return [
      { at: beat + from, y: high, sharp: false },
      { at: beat + to, y: -high, sharp: false },
    ];
  });
  // Two bursts in a row meet in one place.
  const turns = all.filter(({ at }, index) => at !== all[index - 1]?.at);
  if (loop) return turns;
  const end = record.length;
  return [
    ...(turns[0]?.at === 0 ? [] : [{ at: 0, y: 0, sharp: false }]),
    ...turns,
    ...(turns.at(-1)?.at === end ? [] : [{ at: end, y: 0, sharp: false }]),
  ];
}

/** The same turns again and again, so that a strip of paper has no end. */
export function repeated(turns: readonly Knot[], beats: number, times: number): Knot[] {
  return Array.from({ length: times }, (_, round) =>
    turns.map((it) => ({ ...it, at: it.at + round * beats })),
  ).flat();
}

/** How high the pen stands at a moment, for a pen that has to follow its own line. */
export function heightAt(turns: readonly Knot[], moment: number): number {
  let low = 0;
  let high = turns.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if ((turns[middle]?.at ?? 0) <= moment) low = middle;
    else high = middle;
  }
  const from = turns[low];
  const to = turns[high];
  if (!from || !to || to.at <= from.at) return from?.y ?? 0;
  const way = Math.min(1, Math.max(0, (moment - from.at) / (to.at - from.at)));
  return from.y + (to.y - from.y) * (to.sharp ? way : (1 - Math.cos(Math.PI * way)) / 2);
}

export interface Paper {
  /** The width of one beat. */
  beat: number;
  /** How far the pen swings to one side. */
  swing: number;
  /** The length of the arm. A pen on an arm draws a bow, so a tall stroke leans to the right. */
  arm?: number;
}

export interface Piece {
  /** Whether this piece is drawn in red. */
  broken: boolean;
  d: string;
}

/** Half the way of a cosine, as the handle of a curve that looks the same. */
const HANDLE = 0.3642;

const short = (value: number): string => String(Math.round(value * 10) / 10);

/** The line as paths, one for each change of colour. Its middle lies at 0, up is negative. */
export function trace(turns: readonly Knot[], { beat, swing, arm = 0 }: Paper): Piece[] {
  const bow = (y: number) => (arm ? (y * swing) ** 2 / (2 * arm) : 0);
  const point = (x: number, y: number) => `${short(x)} ${short(-y * swing)}`;
  const pieces: Piece[] = [];
  turns.forEach((to, index) => {
    const from = turns[index - 1];
    if (!from || to.at === from.at) return;
    const [x0, x1] = [from.at * beat + bow(from.y), to.at * beat + bow(to.y)];
    let piece = pieces.at(-1);
    if (piece?.broken !== to.sharp) {
      piece = { broken: to.sharp, d: `M${point(x0, from.y)}` };
      pieces.push(piece);
    }
    const across = (to.at - from.at) * beat;
    if (to.sharp) {
      const lean = arm ? (from.y * (to.y - from.y) * swing ** 2) / arm : 0;
      piece.d += `Q${point(x0 + (across + lean) / 2, (from.y + to.y) / 2)} ${point(x1, to.y)}`;
    } else if (from.y === to.y) {
      piece.d += `L${point(x1, to.y)}`;
    } else {
      const reach = across * HANDLE;
      piece.d += `C${point(x0 + reach, from.y)} ${point(x1 - reach, to.y)} ${point(x1, to.y)}`;
    }
  });
  return pieces;
}

/** One record on a piece of paper, from its first beat to its last. */
export const drawn = (record: string, paper: Paper, shape: Shape = {}): Piece[] =>
  trace(knots(record, { strokes: strokesFor(paper.beat), ...shape }), paper);
