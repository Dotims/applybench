/** The movement of one kind of error. It stands next to its name, so a screen reader skips it. */
import { SIGN, signOf } from "../lib/shapes";

interface Props {
  kind: string;
  /** In pixels. */
  width?: number;
  strokes?: number;
}

export function Sign({ kind, width = 144, strokes = 15 }: Props) {
  const high = SIGN.swing + 2;
  return (
    <svg
      className="line"
      width={width}
      height={Math.round((width * 2 * high) / SIGN.beat)}
      viewBox={`0 ${String(-high)} ${String(SIGN.beat)} ${String(2 * high)}`}
      aria-hidden="true"
    >
      {signOf(kind, strokes).map(({ broken, d }) => (
        <path key={d} d={d} className={broken ? "lie" : undefined} />
      ))}
    </svg>
  );
}
