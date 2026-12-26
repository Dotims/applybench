/** The run on a strip of paper. The pen is the handle of the timeline and draws what has happened. */
import { useMemo } from "react";
import { knots } from "../lib/line";
import type { Timeline as Record } from "../lib/replay";
import { Strip, usePen } from "./Strip";
import styles from "./Timeline.module.css";

interface Props {
  record: Record;
  /** The step that is shown, from 0. */
  now: number;
  playing: boolean;
  /** The step in words, for a screen reader. */
  spoken: string;
  onMove: (to: number) => void;
}

/** Milliseconds in which the pen writes one beat while the replay runs. */
const WRITES = 900;

export function Timeline({ record: { record, strength }, now, playing, spoken, onMove }: Props) {
  const beats = record.length;
  const turns = useMemo(
    () => knots(record, { seed: 7, strokes: 9, calm: 0.26, jitter: 0.5, strength }),
    [record, strength],
  );
  const to = now + 1;
  const strip = usePen({ turns, beats, to, writes: playing ? WRITES : undefined });
  return (
    <Strip strip={strip} turns={turns} beats={beats} to={to} plate={to} ahead>
      <input
        className={styles.slider}
        type="range"
        min={1}
        max={beats}
        value={to}
        onChange={(event) => {
          onMove(Number(event.target.value) - 1);
        }}
        aria-label="Step"
        aria-valuetext={`Step ${String(to)} of ${String(beats)}: ${spoken}`}
      />
    </Strip>
  );
}
