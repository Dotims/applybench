/** One beat of the line as a sign next to a word. It says nothing to a screen reader. */
import { drawn } from "../lib/line";

interface Props {
  /** A letter of the line, or several of them. */
  record: string;
  seed?: number;
  /** The width of one beat in pixels. */
  beat?: number;
  swing?: number;
}

export function Beat({ record, seed = 11, beat = 44, swing = 13 }: Props) {
  const width = record.length * beat;
  const height = 2 * swing + 4;
  return (
    <svg
      className="line"
      width={width}
      height={height}
      viewBox={`0 ${String(-height / 2)} ${String(width)} ${String(height)}`}
      aria-hidden="true"
    >
      {drawn(record, { beat, swing }, { seed, calm: 0.36, jitter: 0.6 }).map(({ broken, d }) => (
        <path key={d} d={d} className={broken ? "lie" : undefined} />
      ))}
    </svg>
  );
}
