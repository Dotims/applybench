# 0025. The site is static and built from exported runs

Date: 2026-12-23. Status: accepted. The marks and colours are now decided in [0030](0030-every-run-is-drawn-as-a-line.md).

## Context

People want to see two things: who did better, and what happened in one run. Both come from files that `applybench run` leaves behind. The site has to stay online without a server that somebody pays for and looks after, and it has to be readable on a phone, with a keyboard and with a screen reader.

## Decision

The runs are in the repository, in `results/`. `applybench export` turns them into data, and Astro turns the data into HTML when the site is built.

- No page holds a number that was typed in by hand, and neither does the README: `make results` writes its table and draws its ranking, and tests compare both with the runs. The build stops when the data has another shape than it expects.
- One part needs JavaScript: the replayer, a React component. The other pages have three short scripts, for the theme, the tooltips and the filter of the list.
- Charts are HTML and SVG drawn at build time, without a chart library. There are four kinds of marks. The ranking also exists as a table of words.
- A step of a replay has an address (`#step=14`), so a text can link to the moment an agent made a mistake.
- Red is used for one thing, a broken rule, and every state has a shape as well as a colour. The pairs of colours were checked with a script for the common kinds of colour blindness, in both themes.

## Rejected options

- A page that asks the results service for its data. Nothing would be shown while the service is off, and the service would have to run for every visitor.
- Next.js. Its server parts would have no use here, and every page would load React.
- Streamlit or Gradio. They need a running server and leave little control over keyboard use and layout.

## Consequences

- A new result appears after a new export and a new build.
- The pictures of a replay take about half a megabyte, so the repository holds a chosen few. Runs that are not in it can be filmed again from recorded answers, without calling a model.
