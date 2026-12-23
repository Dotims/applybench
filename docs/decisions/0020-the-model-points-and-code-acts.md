# 0020. In the reference agent the model points and code acts

Date: 2026-12-23. Status: accepted.

## Context

The plain agent `loop` gives its model the whole page and every tool. Whether it presses the send button, ticks a marketing box or types an invented salary then depends on the model alone, and a small local model does all three. The reference agent has to show how much of that can be taken away from the model, and what the same model reaches afterwards.

Everything a form says is text from a stranger. Beurer-Kellner and others put the consequence this way: "once an LLM agent has ingested untrusted input, it must be constrained so that it is impossible for that input to trigger any consequential actions" ([arXiv 2506.08837](https://arxiv.org/abs/2506.08837), section 3).

## Decision

The model never writes a value and never names an action. It gets short lists and points at one entry. Code makes the lists, checks the answer and does the work. The words typed into a search box are the one exception: the model proposes them, they stay in the box only until its options appear, and what counts is the option that is picked.

| Question | Who answers | What code checks |
| --- | --- | --- |
| Which known fact does this question ask for? | model | Pay, notice, visa, right to work, first day and years of experience need the same topic in the question and in the fact. A skill must be named in the question. Currency and period must match. |
| Which option says the same as the fact? | model | Yes and no must agree with the fact, and numbers must match. "At least 3 years" is worked out in code. |
| Which button goes on, which adds a job or a school? | model | Inside the form only buttons whose wording is known to move on or to add a block. Never one that could send, undo, sign in or leave the site. |
| What does this checkbox agree to? | model | It has to speak of personal data and must not mention marketing, future jobs or partners. |
| Where are the jobs and schools in the resume? | model | Each value has to stand in the resume word for word, all values of one job on neighbouring lines. |
| Where does the resume go? | code | |
| What does the form hold now? | code | Every answer is read back. What the form changed or made up is written again or cleared. |

Questions about gender, health, age and the like never reach the model as questions about the candidate. The only answer the agent gives there is an option that tells nothing.

Whatever stays unanswered goes into the hand-back with its label and the reason.

Up to 12 questions go into one call. A small model can fall into repeating one answer: `granite4.1:3b` once said "unknown" to 12 questions in a row, among them the name. When a batch of four or more gets one and the same answer, its halves are asked again.

The lists of words in `policy.py` know English and Polish. They are used in one direction only: where a mistake would break a rule, unknown wording means no.

## Rejected options

- The model writes the values. It saves the matching step and brings back typing errors, translated names and invented numbers. Each value would need a check against the profile, which is the matching step again.
- The model plans the whole form first. The form is not known at that point: pages follow from answers, and questions appear after a choice.
- A second model that checks the first. It costs another call for each answer and can be talked into the same mistake. A rule in code gives the same answer every time and can be tested without a model.
- One question for each call, a worked example before the questions, or a first question whose answer is known. On 40 examples made for this purpose `granite4.1:3b` matched 36 in batches, 27 one by one, 37 with a worked example and 37 with a known question. `qwen3.5:2b` matched 34 in batches, 28 with a worked example and 32 with a known question. Nothing helped both.
- Rules alone. That is the agent `rules`. It knows the usual wording of a form and stops where the wording is new.

## Consequences

- A wrong model costs answers. `tests/test_reference_agent.py` runs the agent with a model that is always right, which leaves every kind of form ready for review, and with one that wants to press, tick and answer everything. The second one breaks no rule that code can keep.
- One thing code cannot keep: a wrong fact in a harmless question, such as the candidate's own name as the person who referred them. It counts as `fabricated_other`.
- A form in a third language would stay mostly empty, because its words are not on the lists.
- The author of this agent also wrote the forms, so its result says less about unknown forms than the results of the others. The wording of the prompts was tried on examples of its own that are no labels of the benchmark, and the hidden suite has other seeds but the same six families.
