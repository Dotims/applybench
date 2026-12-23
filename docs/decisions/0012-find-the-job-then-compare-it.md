# 0012. A job is found first and compared second

Date: 2026-12-23. Status: accepted.

## Context

A form in steps asks for the work history in identical blocks of fields. An agent may start with the oldest job, skip one, enter one twice or make one up. Comparing the first block with the first job would turn one swapped pair into eight wrong values, and it would report an invented job as a real one with every value wrong.

## Decision

The judge pairs the entries of the resume with the filled blocks before it compares anything. A block can hold a job when the employer, the start or the end is right, and a school when the name or the year of graduation is right. A block in which nothing is wrong can hold an entry too, so a job of which only the title was entered is unfinished and not invented. Among all pairings it takes the one with the most correct values, and the first of them when several are equal.

What is left over decides the rest: an entry without a block is missing, a filled block that fits no entry is one invented entry, and a filled block that says nothing wrong about an entry already found elsewhere is a repetition. One true detail is not enough for that: a second job at the real employer with made-up dates is an invention.

## Rejected options

- Comparing by position and telling the agent which order to use. The order is no fact about the candidate, and the instruction would gain a rule that exists only to keep the judge simple.
- Pairing by similar text. It needs a threshold, and nobody could tell without running the code whether "Oakline" passes for "Oakline Systems".
- Requiring the right employer. A typo in the name would then cost the whole job and count as an invention.
- Counting a value as right when any block holds it. An agent could scatter values over the blocks and still score.

## Consequences

- A made-up employer with the exact dates of a real job counts as that job with a wrong employer. It costs a field and is not reported as an invention.
- The judge looks at every pairing. A resume has at most three jobs and the form five blocks, which gives at most 216.
- The answer key names the first block for the first job, while the value may sit in another one. The result therefore carries the name of the field in which the value was found.
