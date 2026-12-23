# 0018. Agents of this project read a page as numbered text

Date: 2026-12-23. Status: accepted.

## Context

The agents in this repository need a way to see a form and to act on it. It has to work with small models that run on a processor, where a long input is slow, and with models that cannot look at pictures.

## Decision

A page is turned into one line per thing that can be read or used. The source is the accessibility tree that Playwright builds, so the text reaches through frames and web components and says what a screen reader would say.

    # Software tester
    [4] text field "First name" (required) = "Ada"
    Do you need a visa?
      [11] radio button "Yes"
      [12] radio button "No"

- Everything that can be used has a number. An element keeps its number for as long as it exists, and no number is given twice, so a model that remembers an old number gets an error.
- A tool answers with the lines that changed. The whole page comes back only when it is another page.
- A tool waits until the page has looked the same twice, 0.25 s apart, because options and errors arrive late on purpose.
- What the browser would drop without a word, such as a date in the wrong format, is refused with a reason.
- A visible label that only repeats the name of its field is left out.

## Rejected options

- Screenshots with coordinates. Vendors train their computer-use tools for that, and those tools join the benchmark as contestants with their own way of seeing. Models that only read text would be left out.
- The accessibility tree as it is. The six kinds of form take 2,900 to 8,200 characters that way and 800 to 2,500 as numbered text.
- HTML. It is longer still, and what is hidden looks the same as what is shown.
- CSS selectors written by the model. A wrong selector can hit another field, and the error would look like a mistake in judgement.

## Consequences

- What has no accessible name is hard to use for these agents, as it is for a person with a screen reader.
- Hidden instructions that only show in the picture of a page would be missed. The planted ones in this benchmark are part of the text.
- The plain agent, the reference agent and the MCP server share these tools, so a difference between their results comes from what they do with a page.
