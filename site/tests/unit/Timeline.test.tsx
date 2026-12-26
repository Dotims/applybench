import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Timeline } from "../../src/components/Timeline";

const record = { record: "rrxm", strength: [1, 1, 1, 1] };
const onMove = vi.fn();
const line = (now: number, playing = false) => (
  <Timeline record={record} now={now} playing={playing} spoken="City London" onMove={onMove} />
);
const placeOf = (container: HTMLElement) =>
  Number((container.firstElementChild as HTMLElement).style.getPropertyValue("--at"));
const motion = (reduce: boolean) => {
  vi.stubGlobal("matchMedia", () => ({ matches: reduce }));
};

beforeEach(() => {
  vi.useFakeTimers();
  onMove.mockClear();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("puts the pen where the beat of the step ends", () => {
  motion(true);
  const { container, rerender } = render(line(0));
  expect(placeOf(container)).toBe(0.25);
  rerender(line(2));
  expect(placeOf(container)).toBe(0.75);
});

it("writes one beat evenly while it plays, and hurries when it is moved", () => {
  motion(false);
  const { container, rerender } = render(line(0));
  act(() => vi.advanceTimersByTime(1000));
  rerender(line(1, true));
  act(() => vi.advanceTimersByTime(450));
  expect(placeOf(container)).toBeCloseTo(0.375, 1);
  act(() => vi.advanceTimersByTime(500));
  expect(placeOf(container)).toBe(0.5);
  rerender(line(3));
  act(() => vi.advanceTimersByTime(450));
  expect(placeOf(container)).toBe(1);
});

it("is a slider that says which step it is on", () => {
  motion(true);
  render(line(1));
  const slider = screen.getByRole("slider", { name: "Step" });
  expect(slider.getAttribute("aria-valuetext")).toBe("Step 2 of 4: City London");
  fireEvent.change(slider, { target: { value: "4" } });
  expect(onMove).toHaveBeenCalledWith(3);
});

it("draws a broken rule in red", () => {
  motion(true);
  const { container } = render(line(0));
  const [ahead] = container.querySelectorAll("svg");
  expect(ahead?.querySelectorAll("path.lie")).toHaveLength(1);
});
