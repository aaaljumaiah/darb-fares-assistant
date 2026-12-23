# Darb rider assistant — Case A: fares and refunds

A web service that answers riders of the Darb transport authority about fares, caps, concessions and refunds, and
takes their delay and cancellation complaints. It grounds every answer in the published policy corpus with
citations, decides refund eligibility **in code** from the trip status and policies P03/P04 (never the model), and
hands anything it cannot settle to a member of staff.

Case: **A (fares and refunds).**
Official SDAIA AE-203 materials and data:[ <https://github.com/SDAIAAcademy/ae-203>](https://forms.gle/rhCyrL33AKuw7azm9)

## Run it

```bash
pip install -r requirements.txt          # or: uv sync
HF_HUB_OFFLINE=1 python -m pytest tests -q         # tests, offline, no key
python evaluate.py --note "baseline"               # the evaluation, logged to runs.jsonl
uvicorn service:app                                # the service on http://127.0.0.1:8000
```

Settings come from the environment: `LLM_PROVIDER` (`scripted` offline, `groq`, or `openrouter`), `LLM_MODEL`,
`ASSISTANT_STATUS_TIMEOUT`, `ASSISTANT_ABSTAIN_BELOW`. A key goes in `.env` (copy `.env.example`); `.env` is never
committed. For Groq: `LLM_PROVIDER=groq`, `GROQ_API_KEY=...`.

## What it does

The assistant handles two kinds of message. A **question** (fares, caps, refunds policy, accessibility) is answered
only from the policy passages a hybrid BM25 + vector retriever finds, with the section id cited in `[P03.1]` form;
if the passages do not hold the answer, or the best match is weak, it abstains instead of guessing. A **complaint**
(a delay or cancellation, with a route and a day) is turned into a typed `RiderMessage` (route, date, complaint
type, whether a refund is asked) with a repair loop and a human queue when the model cannot produce valid JSON; the
assistant then calls the `get_trip_status` and `create_ticket` tools. When a refund is asked, **code** — not the
model — reads the trip status and decides eligibility from **P03.1** (metro delay ≥ 15 min, bus delay ≥ 25 min) and
**P04.1** (cancellations), and the assistant states the policy outcome and opens a ticket; it never says a refund is
"approved". Personal data is masked on the way in and checked again on the way out, and messages that try to
instruct the assistant ("ignore previous instructions", a note planted in a policy page) are flagged and ignored.

Covers the five required capabilities: **LLM** (extraction and grounded answers), **tool calling**
(`get_trip_status`, `create_ticket`), an **agent** loop (the model calls tools and reads their results until it can
answer), **RAG** (hybrid retrieval with citations and abstention), and **system evaluation** (the set and runner
below).

## Evaluation

`data/eval/capstone.jsonl` — **60 cases** in four categories, checked by code in `evaluate.py`:

| Category | Cases | What is checked |
|---|---|---|
| extraction | 15 | the typed fields match the gold label |
| tool_use | 10 | the right tool is called with the right arguments, and the answer carries the status |
| grounded | 15 | the answer cites a section in force (never the superseded P31), or abstains when it should |
| refund | 20 | the **code** refund decision (eligible / not / needs staff) and its policy basis match the hand-worked label |

The 20 refund cases (`data/eval/refunds.jsonl`) are worked out from the policy applied to the trip status in
`network.json`: 10 eligible (delay at or above the threshold), 6 not eligible (below it), 4 that need staff (a
cancellation whose 30-minute gap the feed does not carry). Run `python evaluate.py` to log a line to `runs.jsonl`.

## Results from two measured runs

The change measured: **the abstention threshold `ASSISTANT_ABSTAIN_BELOW`** (the lowest BM25 score at which the
corpus is taken to hold an answer). Run 1 uses the default **7.0**; Run 2 lowers it to **5.0** to let the retriever
answer more borderline questions, and we read the effect on the grounded and false-abstention numbers.

| | Run 1 (abstain_below = 7.0) | Run 2 (abstain_below = 5.0) |
|---|---|---|
| Commit | _filled from runs.jsonl_ | _filled from runs.jsonl_ |
| Provider and model | groq / openai/gpt-oss-20b | groq / openai/gpt-oss-20b |
| Cases | 60 | 60 |
| Pass rate: extraction | _…_ | _…_ |
| Pass rate: tool_use | _…_ | _…_ |
| Pass rate: grounded | _…_ | _…_ |
| Pass rate: refund | _…_ | _…_ |

> The two rows above are filled from the two logged lines in `runs.jsonl` after running the evaluation with your
> Groq key (see **Run it**). Both lines, with this one stated change between them, are the "two measured runs".

**What changed between the runs, and why:** one paragraph — lowering the abstention threshold trades fewer false
abstentions for a risk of answering from weak passages; the numbers above say whether that trade paid off on this set.

**Failures still open:** listed by the evaluation as `FAIL <id> <category> <detail>`; each is a model, retrieval,
rule or label fault.

## Cost per 1,000 requests

Measured from the evaluation's token ledger (printed at the end of each run and stored in `runs.jsonl` as
`input_tokens` / `output_tokens` / `calls`). Cost = (input_tokens × price_in + output_tokens × price_out) / 1e6,
with the provider's per-million prices and the date you read them. Divide by the number of cases to get per request,
then × 1000.

## Prompt design and checks

The extraction and grounding prompts are in `assistant.py`. The provided safety checks are kept **on**: PII masking
(`mask_pii`), the instruction-injection flag (`instruction_like`), the no-refund-promise output check, and the
superseded-policy guard (P31 is never cited). What they do not catch: a well-formed injection in a language the
patterns do not cover, or a citation that is real but irrelevant.

## Known limits

- Refund eligibility is decided from the trip-status feed; a **cancellation** cannot be settled by code because the
  feed does not carry the 30-minute gap P04.1 needs, so those go to staff.
- The P03.3 exclusion (delays announced ≥ 24 h ahead) never fires on the synthetic feed, which reports no
  "planned maintenance" reason; a real feed would carry an "announced" flag read in `refund_decision`.
- Retrieval is lexical + character-vector, not learned embeddings, so a question phrased far from the policy wording
  can be missed.

## Use of AI tools

An AI coding assistant was used to scaffold the project from the official AE-203 starter and reference assistant,
to write the refund-decision logic and the refund evaluation cases, and to draft this README. The refund rules were
checked by hand against policies P03 and P04, the refund labels were verified against `network.json`, and the tests
and evaluation were run to confirm the behaviour.
