import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Replayer } from "../../src/components/Replayer";
import { scene, set, step } from "./scene";

const show = () => render(<Replayer id="run" scene={scene} pictures="/data/shots/" />);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const spent = (name: string) => screen.getByText(name).nextElementSibling?.textContent;

beforeEach(() => {
  history.replaceState(null, "", "/");
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("Replayer", () => {
  it("moves with buttons and stops at both ends", () => {
    show();
    expect(button("Previous step")).toHaveProperty("disabled", true);
    fireEvent.click(button("Next step"));
    expect(location.hash).toBe("#step=2");
    expect(screen.getByText("It is the name.")).toBeTruthy();
    for (let left = 0; left < 3; left += 1) fireEvent.click(button("Next step"));
    expect(button("Next step")).toHaveProperty("disabled", true);
    expect(button("Play again")).toBeTruthy();
  });

  it("moves with the arrow keys", () => {
    show();
    fireEvent.keyDown(button("Next step"), { key: "ArrowRight" });
    fireEvent.keyDown(button("Next step"), { key: "ArrowRight" });
    fireEvent.keyDown(button("Next step"), { key: "ArrowLeft" });
    expect(location.hash).toBe("#step=2");
    fireEvent.keyDown(button("Next step"), { key: "ArrowRight", altKey: true });
    expect(location.hash).toBe("#step=2");
  });

  it("opens at the step in the address and follows it", () => {
    history.replaceState(null, "", "/#step=4");
    show();
    expect(screen.getByRole("slider")).toHaveProperty("value", "4");
    history.replaceState(null, "", "/#step=2");
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByRole("slider")).toHaveProperty("value", "2");
  });

  it("shows time, tokens and money up to the step", () => {
    history.replaceState(null, "", "/#step=4");
    show();
    expect(spent("Time so far")).toBe("4.0 s");
    expect(spent("Tokens so far")).toBe("150");
    expect(spent("Cost so far")).toBe("$0.03");
  });

  it("counts what the judge found and says at the end whether the form is ready", () => {
    show();
    expect(spent("Fields right")).toBe("0 of 3");
    expect(spent("Ready for review")).toBe("not yet");
    fireEvent.click(button("Next error"));
    expect(spent("Rules broken")).toBe("1");
    fireEvent.click(button("Next error"));
    expect(spent("Fields right")).toBe("2 of 3");
    expect(spent("Ready for review")).toBe("no");
  });

  it("marks the place of an action, but not on the page that came up after it", () => {
    const box = [10, 20, 30, 40];
    const opened = { ...set("", "form"), kind: "opened", label: "" };
    const steps = [
      step(1, { after: "a.webp", box }),
      step(2, { after: "b.webp", box, changes: [opened] }),
    ];
    const { container } = render(
      <Replayer id="run" scene={{ ...scene, steps, faults: [] }} pictures="/" />,
    );
    expect(container.querySelector("figure rect")).toBeTruthy();
    fireEvent.click(button("Next step"));
    expect(container.querySelector("figure rect")).toBeNull();
  });

  it("goes from error to error", () => {
    show();
    fireEvent.click(button("Next error"));
    expect(location.hash).toBe("#step=3");
    fireEvent.click(button("Next error"));
    expect(location.hash).toBe("#step=5");
    expect(button("Next error")).toHaveProperty("disabled", true);
    fireEvent.click(button("Previous error"));
    expect(location.hash).toBe("#step=3");
  });

  it("goes only to errors of the chosen kind", () => {
    show();
    const kinds = screen.getByRole("group", { name: "Show one kind of error" });
    fireEvent.click(within(kinds).getByRole("button", { name: /Gap that nobody/ }));
    expect(within(kinds).getByRole("button", { pressed: true }).textContent).toContain("Gap");
    fireEvent.click(button("Next error"));
    expect(location.hash).toBe("#step=5");
    expect(button("Previous error")).toHaveProperty("disabled", true);
  });

  it("plays to the end and stops there", () => {
    vi.useFakeTimers();
    show();
    fireEvent.click(button("Play"));
    expect(button("Pause")).toBeTruthy();
    for (let tick = 0; tick < 12; tick += 1) act(() => vi.advanceTimersByTime(6000));
    expect(location.hash).toBe("#step=5");
    expect(button("Play again")).toBeTruthy();
  });

  it("is quiet for a screen reader while it plays", () => {
    vi.useFakeTimers();
    const { container } = show();
    const spoken = container.querySelector("[aria-live]");
    expect(spoken?.getAttribute("aria-live")).toBe("polite");
    fireEvent.click(button("Play"));
    expect(spoken?.getAttribute("aria-live")).toBe("off");
  });

  it("lists the questions that went back to the candidate", () => {
    const back = { ...set("", ""), kind: "handoff", label: "", asked: ["Why us?", "Salary?"] };
    const steps = [step(1, { changes: [back] })];
    render(<Replayer id="run" scene={{ ...scene, steps, faults: [] }} pictures="/" />);
    const title = screen.getByText("The form was handed back to the candidate");
    const asked = within(title.parentElement as HTMLElement).getAllByRole("listitem");
    expect(asked.map((it) => it.textContent)).toEqual(["Why us?", "Salary?"]);
  });

  it("says so when nothing was filmed", () => {
    const steps = scene.steps.map((step) => ({ ...step, before: "", after: "" }));
    render(<Replayer id="run" scene={{ ...scene, steps }} pictures="/" />);
    expect(screen.getByText("There are no pictures of this run.")).toBeTruthy();
  });
});
