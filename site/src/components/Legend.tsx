/** The words of the line: a calm one, a trembling one, a flat one and a red one. */
import { Beat } from "./Beat";
import styles from "./Legend.module.css";

interface Props {
  /** What a calm, a trembling, a flat and a red line mean here. */
  calm: string;
  jitter: string;
  flat: string;
  burst: string;
}

export function Legend({ calm, jitter, flat, burst }: Props) {
  const words = [
    ["rrr", calm],
    ["www", jitter],
    ["mmm", flat],
    ["xxx", burst],
  ] as const;
  return (
    <ul className={styles.legend}>
      {words.map(([record, meaning]) => (
        <li key={record}>
          <Beat record={record} beat={32} swing={15} />
          {meaning}
        </li>
      ))}
    </ul>
  );
}
