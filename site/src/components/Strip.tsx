/** A line on a strip of paper and the pen that draws it. */
import {
  type CSSProperties,
  type ReactNode,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react";
import { type Knot, heightAt, trace } from "../lib/line";
import styles from "./Strip.module.css";

const BEAT = 40;
const SWING = 24;
const HALF = 26;

export const still = (): boolean => matchMedia("(prefers-reduced-motion: reduce)").matches;

export interface Way {
  turns: readonly Knot[];
  beats: number;
  /** The beat at whose end the pen comes to rest. */
  to: number;
  /** Milliseconds for a way that the pen writes evenly. Any other way it hurries. */
  writes?: number | undefined;
}

/** Takes the pen to its place. On its way there it follows the line. */
export function usePen({ turns, beats, to, writes }: Way): RefObject<HTMLDivElement | null> {
  const strip = useRef<HTMLDivElement>(null);
  const place = useRef(to);

  useEffect(() => {
    const from = place.current;
    const way = to - from;
    const even = way > 0 ? writes : undefined;
    const time = even ?? Math.min(420, 160 + 30 * Math.abs(way));
    const start = performance.now();
    let frame = 0;
    const put = (at: number) => {
      place.current = at;
      strip.current?.style.setProperty("--at", String(at / beats));
      strip.current?.style.setProperty("--y", heightAt(turns, at).toFixed(3));
    };
    const move = (moment: number) => {
      const part = Math.min(1, Math.max(0, (moment - start) / time));
      put(from + way * (even ? part : 1 - (1 - part) ** 3));
      if (part < 1) frame = requestAnimationFrame(move);
    };
    if (still()) put(to);
    else frame = requestAnimationFrame(move);
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [to, writes, beats, turns]);

  return strip;
}

interface Props extends Pick<Way, "turns" | "beats" | "to"> {
  strip: RefObject<HTMLDivElement | null>;
  /** What stands on the pen. */
  plate: ReactNode;
  /** Whether the line can be seen before the pen has drawn it. */
  ahead?: boolean;
  /** A control that lies over the strip. */
  children?: ReactNode;
}

export function Strip({ strip, turns, beats, to, plate, ahead = false, children }: Props) {
  const [first] = useState(
    () => ({ "--at": to / beats, "--y": heightAt(turns, to), "--steps": beats }) as CSSProperties,
  );
  const line = trace(turns, { beat: BEAT, swing: SWING }).map(({ broken, d }) => (
    <path key={d} d={d} className={broken ? "lie" : undefined} />
  ));
  const box = `0 ${String(-HALF)} ${String(beats * BEAT)} ${String(2 * HALF)}`;
  return (
    <div className={styles.strip} ref={strip} style={first}>
      {ahead && (
        <svg
          className={`line ${styles.ahead ?? ""}`}
          viewBox={box}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {line}
        </svg>
      )}
      <svg
        className={`line ${styles.drawn ?? ""}`}
        viewBox={box}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {line}
      </svg>
      {children}
      <div className={styles.pen} aria-hidden="true">
        <span className={styles.needle} />
        <span className={styles.plate}>{plate}</span>
      </div>
    </div>
  );
}
