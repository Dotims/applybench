/** What an agent wrote. A long word breaks at a sign first, and the text itself stays as it was. */
import { Fragment } from "react";
import { pieces } from "../lib/format";

export function Value({ text }: { text: string }) {
  return pieces(text).map((piece, place) => (
    <Fragment key={place}>
      {place > 0 && <wbr />}
      {piece}
    </Fragment>
  ));
}
