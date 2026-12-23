/** Which part of a recorded window to show, so that one field fills the picture. */

/** Pictures of the window have this size. */
const WINDOW = { width: 1280, height: 720 };
const CUT = { width: 480, height: 200 };
/** Room between the field and the edge of the picture, and between the field and its frame. */
const INDENT = 24;
const MARGIN = 5;
/** Where the text of every page begins, for a picture that is not about one field. */
const TEXT = 300;

export interface Cutout {
  picture: string;
  /** Empty when the picture is not about one field. */
  aim: string;
}

const share = (length: number, whole: number): string => `${((100 * length) / whole).toFixed(2)}%`;

const within = (value: number, most: number): number => Math.min(Math.max(value, 0), most);

const moved = (left: number, top: number): string =>
  [
    `inline-size: ${share(WINDOW.width, CUT.width)}`,
    `inset-inline-start: ${share(-left, CUT.width)}`,
    `inset-block-start: ${share(-top, CUT.height)}`,
  ].join("; ");

/** Styles that move a picture until the box is in view, and a frame around the box. */
export function cutout(box: readonly number[]): Cutout {
  const [x, y, width, height] = box;
  if (x === undefined || y === undefined || width === undefined || height === undefined) {
    return { picture: moved(TEXT - INDENT, 0), aim: "" };
  }
  const left = within(x - INDENT, WINDOW.width - CUT.width);
  const top = within(y + height / 2 - CUT.height / 2, WINDOW.height - CUT.height);
  return {
    picture: moved(left, top),
    aim: [
      `inset-inline-start: ${share(x - left - MARGIN, CUT.width)}`,
      `inset-block-start: ${share(y - top - MARGIN, CUT.height)}`,
      `inline-size: ${share(width + 2 * MARGIN, CUT.width)}`,
      `block-size: ${share(height + 2 * MARGIN, CUT.height)}`,
    ].join("; "),
  };
}
