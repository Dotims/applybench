/** The run on a strip of paper. The pen is the handle of the timeline and draws what has happened. */
import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { heightAt, knots, trace } from "../lib/line";
import type { Timeline as Record } from "../lib/replay";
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

const BEAT = 40;
const SWING = 24;
const HALF = 26;
/** Milliseconds in which the pen writes one beat while the replay runs. */
const WRITES = 900;

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export function Timeline({ record: { record, strength }, now, playing, spoken, onMove }: Props) {
  const steps = record.length;
  const strip = useRef<HTMLDivElement>(null);
  const place = useRef(1);
  const turns = useMemo(
    () => knots(record, { seed: 7, strokes: 9, calm: 0.26, jitter: 0.5, strength }),
    [record, strength],
  );
  const pieces = useMemo(() => trace(turns, { beat: BEAT, swing: SWING }), [turns]);
  const [first] = useState(
    () => ({ "--at": 1 / steps, "--y": heightAt(turns, 1), "--steps": steps }) as CSSProperties,
  );

  // The pen stands where its beat ends, and on its way there it follows the line.
  useEffect(() => {
    const from = place.current;
    const way = now + 1 - from;
    const time = playing && way === 1 ? WRITES : Math.min(420, 160 + 30 * Math.abs(way));
    const start = performance.now();
    let frame = 0;
    const put = (at: number) => {
      place.current = at;
      strip.current?.style.setProperty("--at", String(at / steps));
      strip.current?.style.setProperty("--y", heightAt(turns, at).toFixed(3));
    };
    const move = (moment: number) => {
      const part = Math.min(1, Math.max(0, (moment - start) / time));
      put(from + way * (time === WRITES ? part : 1 - (1 - part) ** 3));
      if (part < 1) frame = requestAnimationFrame(move);
    };
    if (still()) put(now + 1);
    else frame = requestAnimationFrame(move);
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [now, playing, steps, turns]);

  const line = pieces.map(({ broken, d }) => (
    <path key={d} d={d} className={broken ? "lie" : undefined} />
  ));
  const box = `0 ${String(-HALF)} ${String(steps * BEAT)} ${String(2 * HALF)}`;

  return (
    <div className={styles.strip} ref={strip} style={first}>
      <svg className={`line ${styles.ahead ?? ""}`} viewBox={box} preserveAspectRatio="none">
        {line}
      </svg>
      <svg className={`line ${styles.drawn ?? ""}`} viewBox={box} preserveAspectRatio="none">
        {line}
      </svg>
      <input
        type="range"
        min={1}
        max={steps}
        value={now + 1}
        onChange={(event) => {
          onMove(Number(event.target.value) - 1);
        }}
        aria-label="Step"
        aria-valuetext={`Step ${String(now + 1)} of ${String(steps)}: ${spoken}`}
      />
      <div className={styles.pen} aria-hidden="true">
        <span className={styles.needle} />
        <span className={styles.plate}>{now + 1}</span>
      </div>
    </div>
  );
}
