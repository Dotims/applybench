# 0029. Rules fill in the contact details before a model is asked

Date: 2026-12-24. Status: accepted.

## Context

The agent [`reference`](0020-the-model-points-and-code-acts.md) asks its model about every question of a form. A small local model turned out to be worst at the easiest ones. In the first 20 forms of a run, `granite4.1:3b` got the first name right 2 times and the last name 6 times. On 5 forms the first name became "a job board", which is how the candidate had found the offer. The expected pay was right 8 times out of 9 and the notice period 9 times out of 11.

The agent `rules` has no model and knows the usual wording of a label. It got both names right on 24 of 26 forms. On the other two the form swapped them when it read the resume, and `rules` does not check what a form fills in. It cannot read a resume either, so it leaves only 5 of the 26 forms ready for review.

## Decision

The agent `hybrid` is `reference` with rules in front of its model.

- A short label that asks for one contact detail is matched by the patterns of `rules`: name, email address, phone number, city, country, profile or website. When the profile lacks that detail, the question goes to the candidate.
- Every other question goes to the model. That includes a label that names two details, such as "Email or phone", and any label of more than six words, because it may ask for the address of somebody else.
- The lists, the checks in code and the work in the browser are those of `reference`. That agent stays as it was, so its published runs can be repeated.

## Rejected options

- Rules for everything that `rules` knows. It also has patterns for pay, notice and years of experience, and they would score higher here than a small model does. A new wording of such a question leads to a wrong answer that breaks a rule, and a name in the wrong field does not.
- The model first and rules for what it leaves open. That would repair the first names it left empty (9 of 20) and keep the ones it got wrong (another 9).
- Showing the model what the rules have matched, as examples. In an earlier trial a worked example helped one of two models and harmed the other (ADR 0020).

## Consequences

- One person wrote the rules and the forms. The patterns recognize every contact detail in the smoke and the public suite, so this agent does better here than it would on a form that asks for a name in new words. There the question goes to the model.
- A page that asks for contact details only costs no call.
- `loop`, `reference` and `hybrid` can run on the same model. The ranking then shows what the model reaches with every decision left to it, with short lists, and without the easy questions.
