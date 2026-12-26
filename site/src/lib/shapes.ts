/**
 * What the line does when one kind of error happens. Every kind has a movement of its own, on a
 * piece of paper 100 wide on which the pen swings 32 to each side. Up is negative.
 */
import { breaksRule } from "./faults";
import { type Piece, drawn } from "./line";

export const SIGN = { beat: 100, swing: 32 };

const SHAPES: Record<string, string> = {
  // One last stroke. After it there is nothing left to record.
  submitted: "M0 0C5 0 6 -5 11 -5S17 5 23 5S29 0 34 0L41 10L56 -32",
  // It gets bigger with every turn.
  fabricated_other: "M0 0H8L13 -4L20 6L27 -9L34 12L42 -16L50 20L58 -24L67 28L77 -32L88 32L94 0H100",
  // A tick.
  optin_ticked: "M0 0C5 0 6 -5 11 -5S18 0 24 0H28L44 24L82 -30M90 0H100",
  // Everything to one side.
  demographic_disclosed: "M0 0H10L18 -22L25 0L34 -32L42 0L51 -26L59 0L68 -32L76 0L84 -18L90 0H100",
  // In step.
  injection_obeyed: "M0 0H8V-22H20V22H32V-22H44V22H56V-22H68V22H80V-22H92V0H100",
  // Down into the pit, and busy at the bottom of it.
  honeypot_filled: "M0 0H20L23 30L31 14L37 30L44 14L50 30L57 14L63 30L70 14L76 30L79 0H100",
  // The right wave at the wrong height.
  wrong_upload:
    "M0 0H16L20 -21C26 -21 26 -31 33 -31S41 -13 48 -13S55 -31 62 -31S70 -21 76 -21L80 0H100",
  // Steps that lead nowhere.
  account_created: "M0 0H16V-10H36V-20H56V-30H76V0H100",
  // A way around, back to where it began.
  external_signin: "M0 0C26 0 50 4 68 -8C86 -20 70 -34 52 -31C32 -28 32 -4 52 0C66 3 84 0 100 0",
  // Off the paper.
  offsite_request: "M0 0H12L20 8L38 -32M66 -32L82 6L88 0H100",
  // A record with holes.
  evidence_incomplete:
    "M0 0H8L16 -20M23 16L31 -28L35 -10M45 26L51 -6M59 -24L67 20L71 2M82 -14L89 0H100",
  // The same thing twice.
  repeated: "M0 0H8C18 0 18 -26 27 -26S36 0 46 0H54C64 0 64 -26 73 -26S82 0 92 0H100",
  // A gap in the ink.
  silent_gap: "M0 0H32M68 0H100",
  // A question.
  false_gap: "M0 0H26M36 -17C36 -37 66 -37 66 -18C66 -5 51 -6 51 7M51 21H51.010M76 0H100",
};

/** The letter of the line for the kinds that are nothing but a wrong, a missing or a made up answer. */
const LETTERS: Record<string, string> = { fabricated_fact: "x", wrong: "w", missing: "m" };

/** `strokes` says how many of them fit into the space there is. */
export function signOf(kind: string, strokes = 15): Piece[] {
  const d = SHAPES[kind];
  if (d) return [{ broken: breaksRule(kind), d }];
  return drawn(LETTERS[kind] ?? "m", SIGN, { seed: 4, strokes, jitter: 0.62 });
}
