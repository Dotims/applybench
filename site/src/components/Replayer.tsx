/** One run, step by step: the window, what was done, the form as the server recorded it, the line. */
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import type { Fault, Scene, Step } from "../lib/data";
import { FAULTS, evidence, faultTitle } from "../lib/faults";
import { dollars, duration, stripName, whole } from "../lib/format";
import { type Voice, contestant, langOf, voiceOf } from "../lib/names";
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
  timelineOf,
  turnsPage,
} from "../lib/replay";
import { Beat } from "./Beat";
import { Changes, named } from "./Changes";
import { Icon } from "./Icon";
import { Legend } from "./Legend";
import { Paper } from "./Paper";
import { Sign } from "./Sign";
import styles from "./Replayer.module.css";
import { Timeline } from "./Timeline";
import { Value } from "./Value";

interface Props {
  /** The name of the run in its address. */
  id: string;
  scene: Scene;
  /** Where the pictures are, with a slash at the end. */
  pictures: string;
}

const WIDTH = 1280;
const HEIGHT = 720;
const KINDS = { model: "Asked the model", tool: "Action", text: "Output" };

const keyOf = ({ kind, fields, label, detail }: Fault): string =>
  [kind, ...fields, label, detail].join(" ");

/** One line for a screen reader that moves along the time line. */
const spoken = (step: Step): string =>
  step.kind === "form"
    ? step.changes.map((it) => `${named(it)} ${it.text}`.trim()).join(", ")
    : step.title;

export function Replayer({ id, scene, pictures }: Props) {
  const { steps } = scene;
  const lang = langOf(scene.task);
  const voice = voiceOf(scene.agent);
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
  /** The steps with an error of the chosen kind. */
  const marks = useMemo(() => faultsByStep(faults), [faults]);
  const kinds = useMemo(
    () => [...new Set(scene.faults.map((fault) => fault.kind))],
    [scene.faults],
  );
  const held = useMemo(() => answersAt(scene, now), [scene, now]);
  const parts = useMemo(() => sections(scene.fields), [scene.fields]);
  const record = useMemo(() => timelineOf(scene), [scene]);

  const step = steps[now];
  const here = scene.faults.filter((fault) => fault.step === now);
  const broken = new Set(here.flatMap(({ rule, fields }) => (rule ? fields : [])));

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
      <div className={`wrap ${styles.desk ?? ""}`}>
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
                data-broken={broken.size > 0 || undefined}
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

        <div className={styles.side}>
          <div className={styles.now}>
            <dl className={styles.spent}>
              <div>
                <dt>Time so far</dt>
                <dd>{duration(step.at)}</dd>
              </div>
              {contestant(scene.agent).model && (
                <>
                  <div>
                    <dt>Tokens so far</dt>
                    <dd>{whole(tokens)}</dd>
                  </div>
                  <div>
                    <dt>Cost so far</dt>
                    <dd>{dollars(usd)}</dd>
                  </div>
                </>
              )}
            </dl>
            <section
              className={styles.step}
              aria-live={playing ? "off" : "polite"}
              aria-atomic="true"
            >
              {step.kind !== "form" && (
                <>
                  <p className={styles.kind}>
                    {KINDS[step.kind]}
                    {step.failed && ", failed"}
                  </p>
                  <p
                    className={styles.title}
                    data-voice={step.kind === "tool" ? "neon" : voice}
                    data-long={step.title.length > 90 || undefined}
                  >
                    {step.title}
                  </p>
                </>
              )}
              {step.why && <p data-voice={voice}>{step.why}</p>}
              <Changes changes={step.changes} lang={lang} voice={voice} broken={broken} />
              {[...Map.groupBy(here, (fault) => fault.kind)].map(([it, all], _, notes) => (
                <Note
                  key={it}
                  kind={it}
                  brief={notes.length > 2}
                  faults={all}
                  shown={step.changes.map((change) => change.label)}
                  lang={lang}
                  voice={voice}
                />
              ))}
              {step.result && (
                <details>
                  <summary>What the agent got back</summary>
                  <pre>{step.result}</pre>
                </details>
              )}
            </section>
          </div>

          <Paper
            parts={parts}
            held={held}
            now={now}
            moving={playing}
            lang={lang}
            voice={voice}
            mark={(field) => markAt(scene, field, now)}
            tally={tallyAt(scene, now)}
            scored={scene.scored}
            ready={now === last ? scene.ready : null}
          />
        </div>
      </div>

      <div
        className={`sheet low ${styles.deck ?? ""}`}
        style={{ viewTransitionName: stripName(id) }}
      >
        <div className="wrap">
          <div className={styles.controls}>
            <button type="button" onClick={play} className={styles.play}>
              <Icon name={playing ? "pause" : "play"} />
              <span>{playing ? "Pause" : now === last ? "Play again" : "Play"}</span>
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
                  <span>Previous error</span>
                  <Beat record="x" beat={26} swing={11} />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (ahead !== null) jump(ahead);
                  }}
                  disabled={ahead === null}
                >
                  <Beat record="x" beat={26} swing={11} />
                  <span>Next error</span>
                  <Icon name="next" />
                </button>
              </p>
            )}
          </div>
          <Timeline
            record={record}
            now={now}
            playing={playing}
            spoken={spoken(step)}
            onMove={jump}
          />
        </div>
      </div>

      <div className={`wrap ${styles.after ?? ""}`}>
        <Legend
          calm="written, nothing wrong with it"
          jitter="a mistake"
          flat="nothing written in this step"
          burst="a rule was broken"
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
                    <Sign kind={fault.kind} width={48} strokes={7} />
                    <span>
                      <b data-rule={fault.rule || undefined}>{faultTitle(fault.kind)}</b>
                      {fault.label && (
                        <span className={styles.about} lang={lang}>
                          {fault.label}
                        </span>
                      )}
                    </span>
                    <span data-voice={fault.detail && fault.label ? voice : undefined}>
                      <Value text={evidence(fault, fault.kind)} />
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
    </div>
  );
}

interface NoteProps {
  kind: string;
  /** Names the error and explains nothing, when there are many. */
  brief: boolean;
  faults: Fault[];
  /** The questions that this step has shown already. */
  shown: string[];
  lang: string;
  voice: Voice;
}

function Note({ kind, brief, faults, shown, lang, voice }: NoteProps) {
  const others = faults.filter(({ label }) => label && !shown.includes(label));
  return (
    <div className={styles.note} data-rule={FAULTS[kind]?.rule || undefined}>
      <p>
        <b>{faultTitle(kind)}.</b> {!brief && FAULTS[kind]?.text}
      </p>
      {others.length > 0 && (
        <ul>
          {others.map((fault) => (
            <li key={keyOf(fault)}>
              <span lang={lang}>{fault.label}</span>{" "}
              {fault.detail && (
                <b data-voice={voice}>
                  <Value text={fault.detail} />
                </b>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
