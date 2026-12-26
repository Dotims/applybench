# 0030. Every run is drawn as a line

Date: 2026-12-26. Status: accepted. It replaces what [0025](0025-a-static-site-from-exported-runs.md) says about marks and colours.

## Context

The first site showed a run as a row of small boxes in pale colours, set in Archivo and Chivo Mono. The boxes were right, but a visitor had to study the legend before a row said anything, and the pages looked like any other dashboard.

## Decision

An agent is a pen of a chart recorder, like the ones in a lie detector. Its line has four movements, and they mean the same on every page, in the replays and in the README:

| Movement  | One beat for each field                 | One beat for each form         |
| --------- | --------------------------------------- | ------------------------------ |
| calm wave | right                                   | ready for review               |
| jitter    | wrong                                   | not ready, no rule was broken  |
| flat line | missing, or a gap that was not reported | nothing right                  |
| red burst | made up, or against a rule              | a rule was broken              |

- `site/src/lib/line.ts` turns a record of letters into a path. It uses no chance and looks at no page, so the same run has the same line everywhere, and unit tests can check it.
- The letters come from the export, one for each field (`marks`), next to the answers that broke a rule. The start page shows the same form for all agents, taken from the published runs.
- Yellow is the paper and red is a broken rule. Everything else is black and white. Each movement can be told from the others without its colour.
- What an agent wrote is set in a voice of its own: one of the five typefaces of the Monaspace family. They have the same width, so a word can change its voice without moving the words around it.
- Every kind of error has a movement of its own beside its name.
- A pen moves to draw what was recorded, in the order in which it happened. People who asked for less motion get the finished line, and the paper on the start page has a button that stops it.

## Rejected options

- Bars, or a table with icons. They are easier to compare, and they hide how an agent behaves. The figures stand next to every line, and the ranking is still there as a table of words.
- A colour for each agent. With seven of them red would lose its meaning.
- Random noise in the strokes. The line would change with every visit, and a test could not say what it should look like.

## Consequences

- Nobody can read a number from the height of a stroke. In the ranking a form with more wrong fields shakes harder and one with more broken rules jumps higher, and the exact numbers are in the text beside it.
- A change in `line.ts` changes every line on the site at once. The ranking in the README follows after `make results`, and a test fails until it does.
- Each voice that a page uses adds 23 to 54 kB, and 141 to 180 kB more when it has to write Polish letters.
