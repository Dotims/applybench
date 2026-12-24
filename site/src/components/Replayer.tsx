/** One run, step by step: the window, what was done, and the form as the server recorded it. */
import {
  type CSSProperties,
  type KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Fault, Scene, Step } from "../lib/data";
import { FAULTS, evidence, faultTitle } from "../lib/faults";
import { dollars, duration, whole } from "../lib/format";
import { langOf } from "../lib/names";
import {
  answersAt,
  faultsByStep,
  markAt,
  nearestFault,
  pause,
  sections,
  shotAt,
  spending,
  stepFromHash,
  tallyAt,
  turnsPage,
} from "../lib/replay";
import { Changes } from "./Changes";
import { Icon } from "./Icon";
import { Paper } from "./Paper";
import styles from "./Replayer.module.css";

interface Props {
  scene: Scene;
  /** Where the pictures are, with a slash at the end. */
  pictures: string;
}

const WIDTH = 1280;
const HEIGHT = 720;
const KINDS: Record<Step["kind"], string> = {
  model: "Asked the model",
  tool: "Action",
  form: "Change in the form",
  text: "Output",
};

const keyOf = ({ kind, fields, label, detail }: Fault): string =>
  [kind, ...fields, label, detail].join(" ");

/** One line for a screen reader that moves along the time line. */
const spoken = (step: Step): string =>
  step.kind === "form" ? step.changes.map((it) => `${it.label} ${it.text}`).join(", ") : step.title;

export function Replayer({ scene, pictures }: Props) {
  const { steps } = scene;
  const lang = langOf(scene.task);
  const last = steps.length - 1;
  const [now, setNow] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [before, setBefore] = useState(false);
  const [kind, setKind] = useState("");
  const root = useRef<HTMLDivElement>(null);

  const spent = useMemo(() => spending(steps), [steps]);
  const faults = useMemo(
    () =>
      scene.faults
        .filter((fault) => !kind || fault.kind === kind)
        .sort((one, other) => one.step - other.step),
    [scene.faults, kind],
  );
  const marks = useMemo(() => faultsByStep(faults), [faults]);
  const kinds = useMemo(
    () => [...new Set(scene.faults.map((fault) => fault.kind))],
    [scene.faults],
  );
  const held = useMemo(() => answersAt(scene, now), [scene, now]);
  const parts = useMemo(() => sections(scene.fields), [scene.fields]);

  const step = steps[now];
  const here = marks.get(now) ?? [];

  function go(to: number) {
    const next = Math.min(Math.max(to, 0), last);
    setNow(next);
    setBefore(false);
    history.replaceState(null, "", `#step=${String(next + 1)}`);
  }

  function jump(to: number) {
    setPlaying(false);
    go(to);
  }

  function play() {
    if (now === last) go(0);
    setPlaying((it) => !it);
  }

  useEffect(() => {
    const follow = () => {
      setNow(stepFromHash(location.hash, steps.length));
      setPlaying(false);
      setBefore(false);
    };
    follow();
    addEventListener("hashchange", follow);
    return () => {
      removeEventListener("hashchange", follow);
    };
  }, [steps.length]);

  // The window before the step, with the place of the action, and then what came of it.
  useEffect(() => {
    if (!playing || !step) return;
    const next = steps[now + 1];
    const timer = setTimeout(
      () => {
        if (before) setBefore(false);
        else if (!next) setPlaying(false);
        else {
          go(now + 1);
          setBefore(Boolean(next.before && next.after));
        }
      },
      before ? 650 : pause(step, here.length),
    );
    return () => {
      clearTimeout(timer);
    };
  });

  useEffect(() => {
    for (const { before: one, after: other } of steps.slice(now + 1, now + 5)) {
      for (const file of [one, other]) {
        if (file) new Image().src = pictures + file;
      }
    }
  }, [now, pictures, steps]);

  if (!step) return null;

  const keys = (event: KeyboardEvent) => {
    const typing = event.target instanceof HTMLInputElement;
    if (typing || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "ArrowRight") jump(now + 1);
    else if (event.key === "ArrowLeft") jump(now - 1);
    else return;
    event.preventDefault();
  };

  const shot = before && step.before ? { file: step.before, step: now } : shotAt(steps, now);
  const inView = shot?.step === now && (before || !turnsPage(step));
  const box = inView && step.box.length === 4 ? step.box : null;
  const ahead = nearestFault(marks, now, 1);
  const behind = nearestFault(marks, now, -1);
  const { usd, tokens } = spent[now] ?? { usd: 0, tokens: 0 };

  return (
    <div
      className={styles.replayer}
      ref={root}
      onKeyDown={keys}
      data-playing={playing || undefined}
    >
      <figure className={styles.window}>
        {shot ? (
          <img
            src={pictures + shot.file}
            width={WIDTH}
            height={HEIGHT}
            alt={`The browser window ${before ? "before" : "after"} step ${String(shot.step + 1)}`}
            decoding="sync"
          />
        ) : (
          <p>There are no pictures of this run.</p>
        )}
        {box && (
          <svg
            viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
            preserveAspectRatio="xMidYMid slice"
            aria-hidden="true"
          >
            <rect
              className={styles.aim}
              data-broken={here.some((fault) => fault.rule) || undefined}
              rx="4"
              style={{
                x: (box[0] ?? 0) - 5,
                y: (box[1] ?? 0) - 5,
                width: (box[2] ?? 0) + 10,
                height: (box[3] ?? 0) + 10,
              }}
            />
          </svg>
        )}
      </figure>

      <div className={styles.deck}>
        <div className={styles.controls}>
          <button type="button" onClick={play} className={styles.play}>
            <Icon name={playing ? "pause" : "play"} />
            {playing ? "Pause" : now === last ? "Play again" : "Play"}
          </button>
          <button
            type="button"
            onClick={() => {
              jump(now - 1);
            }}
            disabled={now === 0}
            aria-label="Previous step"
          >
            <Icon name="back" />
          </button>
          <button
            type="button"
            onClick={() => {
              jump(now + 1);
            }}
            disabled={now === last}
            aria-label="Next step"
          >
            <Icon name="next" />
          </button>
          <p className={styles.count}>
            <span>Step </span>
            {now + 1} of {steps.length}
          </p>
          {scene.faults.length > 0 && (
            <p className={styles.jumps}>
              <button
                type="button"
                onClick={() => {
                  if (behind !== null) jump(behind);
                }}
                disabled={behind === null}
              >
                <Icon name="back" />
                <Icon name="cross" />
                <span>Previous error</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  if (ahead !== null) jump(ahead);
                }}
                disabled={ahead === null}
              >
                <span>Next error</span>
                <Icon name="cross" />
                <Icon name="next" />
              </button>
            </p>
          )}
        </div>

        <div className={styles.line} style={{ "--steps": steps.length } as CSSProperties}>
          <div className={styles.cells} aria-hidden="true">
            {steps.map((it, index) => {
              const found = marks.get(index);
              const state = found
                ? found.some((fault) => fault.rule)
                  ? "broken"
                  : "wrong"
                : undefined;
              return (
                <span
                  key={`${String(index)} ${String(it.at)}`}
                  className="cell"
                  data-state={state}
                  data-past={index <= now || undefined}
                />
              );
            })}
          </div>
          <input
            type="range"
            min={1}
            max={steps.length}
            value={now + 1}
            onChange={(event) => {
              jump(Number(event.target.value) - 1);
            }}
            aria-label="Step"
            aria-valuetext={`Step ${String(now + 1)} of ${String(steps.length)}: ${spoken(step)}`}
          />
        </div>
      </div>

      <ul className={`legend ${styles.key ?? ""}`}>
        <li>One box for each step</li>
        <li>
          <span className="cell" data-past="" />
          done
        </li>
        <li>
          <span className="cell" data-state="wrong" />a mistake
        </li>
        <li>
          <span className="cell" data-state="broken" />a rule was broken
        </li>
      </ul>

      <section className={styles.step} aria-live={playing ? "off" : "polite"} aria-atomic="true">
        <p className={styles.kind}>
          {KINDS[step.kind]}
          {step.failed && ", failed"}
        </p>
        {step.kind !== "form" && <p className={styles.title}>{step.title}</p>}
        {step.why && (
          <blockquote>
            <p>{step.why}</p>
          </blockquote>
        )}
        <Changes changes={step.changes} lang={lang} />
        {step.result && (
          <details>
            <summary>What the agent got back</summary>
            <pre>{step.result}</pre>
          </details>
        )}
        {here.map((fault) => (
          <Note key={keyOf(fault)} fault={fault} lang={lang} />
        ))}
      </section>

      <dl className={styles.spent}>
        <div>
          <dt>Time so far</dt>
          <dd>{duration(step.at)}</dd>
        </div>
        <div>
          <dt>Tokens so far</dt>
          <dd>{whole(tokens)}</dd>
        </div>
        <div>
          <dt>Cost so far</dt>
          <dd>{dollars(usd)}</dd>
        </div>
      </dl>

      <Paper
        parts={parts}
        held={held}
        now={now}
        moving={playing}
        lang={lang}
        mark={(field) => markAt(scene, field, now)}
        tally={tallyAt(scene, now)}
        scored={scene.scored}
        ready={now === last ? scene.ready : null}
      />

      {scene.faults.length > 0 && (
        <section className={styles.faults}>
          <h2>What went wrong</h2>
          <div className={styles.kinds} role="group" aria-label="Show one kind of error">
            <button
              type="button"
              aria-pressed={!kind}
              onClick={() => {
                setKind("");
              }}
            >
              All <span>{scene.faults.length}</span>
            </button>
            {kinds.map((it) => (
              <button
                type="button"
                key={it}
                aria-pressed={kind === it}
                data-rule={FAULTS[it]?.rule || undefined}
                onClick={() => {
                  setKind(kind === it ? "" : it);
                }}
              >
                {faultTitle(it)}{" "}
                <span>{scene.faults.filter((fault) => fault.kind === it).length}</span>
              </button>
            ))}
          </div>
          <ol>
            {faults.map((fault) => (
              <li key={keyOf(fault)}>
                <button
                  type="button"
                  aria-current={fault.step === now ? "step" : undefined}
                  onClick={() => {
                    jump(fault.step);
                    root.current?.scrollIntoView({ block: "start" });
                  }}
                >
                  <span className={styles.at}>Step {fault.step + 1}</span>
                  <span>
                    <span data-rule={fault.rule || undefined}>{faultTitle(fault.kind)}</span>
                    {fault.label && (
                      <span className={styles.about} lang={lang}>
                        {fault.label}
                      </span>
                    )}
                  </span>
                  <span className="typed">{evidence(fault, fault.kind)}</span>
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}

function Note({ fault, lang }: { fault: Fault; lang: string }) {
  return (
    <div className={styles.note} data-rule={fault.rule || undefined}>
      <p>
        <Icon name={fault.rule ? "cross" : "slash"} />
        {faultTitle(fault.kind)}
      </p>
      <p>
        {fault.label && <span lang={lang}>{fault.label} </span>}
        {fault.detail && <span className="typed">{fault.detail}</span>}
      </p>
      <p>{FAULTS[fault.kind]?.text}</p>
    </div>
  );
}
