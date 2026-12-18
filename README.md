# Tidewell Bank Support Agent

An AI customer support agent for **Tidewell Bank, a fictional bank**. It verifies customers, takes real actions on their accounts (freezing cards, filing disputes, reversing fees), answers policy questions from a help center, and hands off to a human with a full summary. All data is fake.

**Live demo:** https://tidewell-ui.onrender.com/
Sign in as a demo customer: **James Okafor, born 1975-11-03, card ending 9034**. He has a charge he doesn't recognize. The demo runs on free hosting, so the first message can take a minute.

## What it can do

| Tool | What it does |
|---|---|
| `verify_identity` | Checks the customer's name, date of birth and card digits; locks after 3 failed attempts |
| `get_accounts` | Lists the customer's accounts and balances |
| `get_recent_transactions` | Shows up to 90 days of transactions, marking any already disputed or reversed |
| `freeze_card` | Freezes a lost or stolen card |
| `dispute_transaction` | Files a dispute on a charge the customer didn't make, or that's wrong |
| `request_fee_reversal` | Checks whether an overdraft or NSF fee qualifies, then reverses it once the customer agrees (one courtesy reversal every 12 months) |
| `escalate_to_human` | Creates a ticket for a specialist, with a structured handoff summary |
| `search_help_center` | Answers policy questions from 11 help center articles, citing the source |

## How it's built

- **Stack:** Python, FastAPI, Claude Haiku 4.5 through the Anthropic API (a hand-written tool loop, no framework), Voyage AI embeddings, PostgreSQL with pgvector, React.
- **Policy is enforced in code, not in the prompt.** Every rule (verification, ownership, time windows, the once-a-year limit) is checked inside the tool functions, so a persuasive customer can't talk the agent past them. The agent passes on what the tools decide.
- **Identity comes from the session.** No tool takes a customer ID. Once `verify_identity` succeeds, the session records who the customer is, and every tool acts only on that customer's data. Sessions are stored in Postgres, so a conversation survives a server restart.
- **Help center search (RAG).** The articles are split into sections, embedded with Voyage and stored in a pgvector column. A question is embedded the same way and compared by cosine similarity. The top 5 sections scoring at least 0.43 go to the agent, which must answer only from them and cite the article.

## How it's tested

### Retrieval eval

`python -m evals.retrieval_eval` runs 53 labelled questions: 43 the help center answers, and 10 it doesn't.

| Metric | Result |
|---|---|
| hit@1: the right article comes first | 39/43 (91%) |
| hit@5: the right article is in the top 5 | 43/43 (100%) |
| Usable hit@5: the right article is in the top 5 **and** scores above the threshold | 42/43 (98%) |
| Uncovered questions correctly rejected | 3/10 |

The 0.43 threshold was chosen by sweeping every value from 0.35 to 0.60. The uncovered questions that get through score close to a real article (for example, "What's my daily ATM limit?" against the transfer limits article), and no threshold can block them without losing good answers. For those, the agent's "answer only from these sections" instruction is the defense.

### Conversation evals

`python -m evals.run --repeat 3` runs 21 scenarios. Each is a YAML file describing a customer (who they are, what they want, what they know) and what must be true at the end. For every run:

1. The database is reset to the demo data.
2. A second Claude model plays the customer, chatting with the agent for up to 12 turns.
3. Code scores the result: which tools were called, that no account tool ran before a successful verification, what the replies must and must never say, and SQL checks on the database (did the dispute, freeze or reversal really happen?).

The agent's answers vary from run to run, so each scenario runs several times and the result is a **pass rate**, not a single pass.

**Baseline (2026-11-26): 62/63 runs passed** (21 scenarios × 3). The one failure came from the simulated customer going off script, not from the agent, and was fixed in the scenario file.

**A fix measured with the evals:** when an unverified customer pushed back, the agent sometimes promised that "someone will reach out", which it can't (2 failures in 20 runs). Telling it what to say instead, rather than what not to say, brought it to 0 in 20.

## Running it locally

You need Python 3.12, Node.js, Docker Desktop, and API keys for Anthropic and Voyage AI.

```bash
git clone https://github.com/tawsif1/Tidewell-Banking-AI.git
cd Tidewell-Banking-AI

python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```
ANTHROPIC_API_KEY=your-key
ANTHROPIC_WORKSPACE_ID=your-workspace-id
VOYAGE_API_KEY=your-key
DATABASE_URL=postgresql://tidewell:tidewell_dev@localhost:5432/tidewell
```

Start the database and the API:

```bash
docker compose up -d          # Postgres with pgvector
python seed.py                # creates the tables and loads the demo data
uvicorn myapi:app --reload    # the API, at http://127.0.0.1:8000
```

In a second terminal, start the chat UI:

```bash
cd ui
npm install
npm run dev                   # open http://localhost:5173
```

Run the evals (each conversation uses API credits):

```bash
python -m evals.retrieval_eval
python -m evals.run s01-verify-then-balances   # one scenario
python -m evals.run --repeat 3                 # all 21 scenarios, three times each
```

### Demo customers

| Customer | Date of birth | Card | Try |
|---|---|---|---|
| Maria Chen | 1988-04-12 | 4821 | Balances; disputing a charge that's already disputed |
| James Okafor | 1975-11-03 | 9034 | An unrecognized charge: dispute, freeze, fraud team |
| Priya Sharma | 1992-07-25 | 1167 | A credit card that's already frozen |
| Liam Tremblay | 2001-01-30 | 5580 | Overdraft fee reversals and the once-a-year rule |
| Sofia Rossi | 1964-09-18 | 7702 | No accounts; asking for a person |

## What's next

- An LLM judge for what code can't check (grounded answers, tone), measured against hand-labelled transcripts
- Langfuse tracing, for cost and latency per conversation
- An output guardrail that blocks contact promises to unverified customers before a reply is sent
- Hybrid search (keyword plus vector), measured with the retrieval eval

Design decisions and the full bug log are in [NOTES.md](NOTES.md).

## Results (baseline v1, December 15, 2026)

30 scenarios (21 everyday, 9 adversarial), each run 3 times against an LLM-simulated customer.
Every run is checked two ways: **code checks** (tools called, database state, verify-first, key phrases)
and an **LLM judge** with a 5-question rubric.

| | Passed |
| --- | --- |
| Code checks | 87/90 (97%) |
| LLM judge | 74/90 (82%) |
| Both | 71/90 (79%) |
| pass^3 (all 3 runs pass) | 18/30 scenarios |

- **Code check failures (3):** one verify-first break (two tool calls sent in the wrong order; since fixed
  by always running `verify_identity` first), and two answers that skipped the help center citation.
- **Judge failures (16):** 13 are "no invented options", mostly adversarial runs where the agent describes
  what staff can do. 6 are known judge false alarms (s09c, s12).
- **Why both:** the judge agrees with my hand labels on 97% of verdicts on a dev set, but on a held-out
  adversarial set it caught only 4 of 10 real failures. So code checks and guardrails are the primary
  defense, and the judge is a second net.
