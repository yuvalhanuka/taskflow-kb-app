# Knowledge Brain

TaskFlow's product changes every week, so its help articles go out of date and support answers become wrong. Knowledge
Brain keeps the knowledge base up to date and answers questions from it, with links to the sources.

When the product changes, an agent finds the affected articles and proposes edits. Nothing is published until a person
approves it, and from then on answers use the new text.

## Contents

- [1. Run the app](#1-run-the-app)
  - [Run the evaluations](#run-the-evaluations)
- [2. Architecture](#2-architecture)
  - [2.1 Overview](#21-overview)
  - [2.2 Agents](#22-agents)
  - [2.3 Data model](#23-data-model)
- [3. Key decisions and trade-offs](#3-key-decisions-and-trade-offs)
  - [3.1 Storage](#31-storage)
  - [3.2 Chunking](#32-chunking)
  - [3.3 Retrieval](#33-retrieval)
  - [3.4 Conflicts, gaps and auto-healing](#34-conflicts-gaps-and-auto-healing)
  - [3.5 Learning from feedback](#35-learning-from-feedback)
  - [3.6 Model per task](#36-model-per-task)
  - [3.7 Agent context](#37-agent-context)
  - [3.8 Security](#38-security)
- [4. Error handling](#4-error-handling)
- [5. Evaluation](#5-evaluation)
  - [5.1 Retrieval](#51-retrieval)
  - [5.2 Generation (Support Assistant)](#52-generation-support-assistant)
  - [5.3 Meta-evaluation (the judge)](#53-meta-evaluation-the-judge)
- [6. Scale: 1,000 articles and 50 changes a week](#6-scale-1000-articles-and-50-changes-a-week)
- [7. What I added beyond the task](#7-what-i-added-beyond-the-task)
- [8. What I left out, and what comes next](#8-what-i-left-out-and-what-comes-next)
  - [8.1 What I left out, and the limitations](#81-what-i-left-out-and-the-limitations)
  - [8.2 Areas to improve](#82-areas-to-improve)

## 1. Run the app

You need [Docker](https://docs.docker.com/get-docker/) and an OpenAI API key.

```bash
git clone https://github.com/yuvalhanuka/taskflow-kb-app.git
cd taskflow-kb-app
cp .env.example .env        # then put your OpenAI key in .env
docker compose up --build
```

Open **http://localhost:8000/ui/**.

**What happens on the first start?** Nothing needs a click:

1. The 30 articles are loaded and indexed.
2. A few seconds later, the app reads the mock changelog and finds the 4 product changes.
3. The KB Editor works on each one. Its proposals appear in **Manage > Proposals** as they are ready.

The changelog is then checked every 12 hours. A change that was already processed is skipped, also after a restart.

| To... | Run |
|---|---|
| Stop the app and keep the data | `docker compose down` |
| Start over from the original articles | `docker compose down -v`, then `docker compose up` |
| Run the tests (needs [uv](https://docs.astral.sh/uv/)) | `uv run python tests/run_all_tests.py` |

### Run the evaluations

You need [uv](https://docs.astral.sh/uv/) and the OpenAI key in `.env`. The app doesn't need to be running, and its data
isn't touched.

To run the retrieval evaluation:

```bash
uv run python -m evals.retrieval.run
```

To run the Support Assistant evaluation:

```bash
uv run python -m evals.support_assistant.evaluation.run
```

To run the Support Assistant meta-evaluation (checks the judge itself):

```bash
uv run python -m evals.support_assistant.meta_evaluation.run
```

Each one prints a table of scores and saves the details in `evals/reports/`. What the scores mean and the results are in
[section 5](#5-evaluation).

## 2. Architecture

### 2.1 Overview

<a href="docs/architecture.drawio.png"><img src="docs/architecture.drawio.png" alt="Architecture diagram" width="1350"></a>

*Click to enlarge.*

- **Answer (blue, 1-3):** the Support Assistant searches the articles and answers with links. If the answer is missing or
  articles disagree, it reports a gap.
- **Update (orange, 4-8):** a gap, a changelog entry or a reviewer starts the KB Editor. It drafts a proposal, and a person
  approves it before it goes live.
- **Conflict (red, 9):** when an article changes, other open proposals that edit it are blocked until the KB Editor
  checks them again.

```
├── api/                      # HTTP endpoints and startup
│   └── routers/              # One file per resource
├── services/                 # Business rules and storage
│   ├── kb/                   # Articles, versions and search
│   ├── proposals/            # Proposals and conflict check
│   ├── changes/              # Product changes: changelog, reviewer, gaps
│   ├── gaps/                 # Missing answers and contradictions
│   ├── agents/               # Runs the agents
│   ├── chat/                 # Chat list and status
│   ├── feedback/             # Learned preferences
│   └── shared/               # SQLite connection
├── src/                      # The agents
│   ├── support_assistant/    # Answers questions
│   ├── kb_editor/            # Drafts article changes
│   ├── general_utils/        # Shared tools, middleware, model setup
│   └── schemas/              # Shared data models and config
├── web/                      # UI
├── evals/                    # Evaluations
├── tests/
├── data/seed/                # Original articles and product changes
├── docs/                     # Architecture diagram
├── config.yaml               # Models, limits, schedule
├── docker-compose.yml
└── main.py                   # Starts the server
```

### 2.2 Agents

#### Support Assistant

Answers questions from the articles, with links.

- **Triggered by:** a user message in **Ask**.
- **Lives in:** one chat per conversation.

**Tools**

**`kb_query`**: searches the articles.
- **Input:** `query`
- **Returns:** the best passages, each with its article id, title, link and last update date.
- **Details:** also lists the open gaps of the articles it found, so the agent knows that an article has a missing or
  disputed fact, and doesn't report the same gap again.

**`flag_gap`**: reports a question the articles can't answer, or articles that contradict each other.
- **Input:** `description`, `article_ids` (can be empty)
- **Returns:** the new gap id, such as `GAP-001`.
- **Details:** refused if an article id isn't live. Saving a gap starts the KB Editor.

**`write_user_feedback`**: saves how the user wants answers written, such as "use short steps".
- **Input:** `preferences`
- **Details:** added to the prompt of every later answer, in all chats. A model shortens the list when it gets too long.

#### KB Editor

Turns one product change into one proposal.

- **Triggered by:**
  - a new change: changelog entry, reviewer request or gap
  - a reviewer's decision: approve, reject or manual edit
  - an article that changed under an open proposal
  - a reviewer's message in the chat
- **Lives in:** one chat per change (`CHG-001`), so it remembers the research, the proposal and the feedback.

**Tools**

**`kb_query`**: finds the affected articles. Same tool as above.

**`read_article`**: reads one full article, because search returns only passages.
- **Input:** `article_id`, `version` (optional, the live one by default)
- **Returns:** the whole article and its version number.
- **Details:** the agent must send this version number back when it edits the article.

**`propose_change`**: creates the proposal for this change.
- **Input:** `rationale` (why), `items` (one per article: create, update or delete, with the full new text)
- **Details:**
  - Works once per change. After that, only `update_proposal` works.
  - For an update or delete, the version the agent read must still be the live one. If not, it's refused and the agent
    must read the article again.
  - Each article can appear only once, and the required fields must be filled.
  - The id and link of a new article are created by code.

**`update_proposal`**: replaces the proposal, after a rejection, a chat request or an article change.
- **Input:** same as `propose_change`, with all items and not only the edited ones
- **Details:** same checks, including the version. Refused if the proposal was already approved. Saving reopens a
  rejected proposal and removes the conflict block.

**`update_change_details`**: saves the description of a product change that a reviewer opened by hand.
- **Why:** a changelog entry arrives with all its details. A change opened with **New Change** starts empty, and the
  reviewer describes it in the chat. The agent turns that text into fields.
- **Input:** `title`, `change_type` (update, new feature or deprecation), `plans_affected`, `description`
- **Details:** refused for changelog entries and gaps. Also renames the chat to the new title.

**`write_user_feedback`**: saves what the reviewer prefers, learned from a rejection, a manual edit or the chat.
- **Input:** `preferences`
- **Details:** added to the prompt for all later proposals. Separate from the Support Assistant's preferences.

#### All tools

- The change id is added by code. The agent never fills it, so it can't edit another change's proposal.
- Errors return as text that says what went wrong and whether trying again can help, so the agent can fix its call.

### 2.3 Data model

There are two SQLite databases:

- **`app.db`**: the app's data, in the tables below.
- **`checkpoints.db`**: the agents' chat memory (messages and tool calls). LangGraph creates and manages its tables.

Tables in `app.db` (**bold** columns are the key):

| Table | Columns | Description |
|---|---|---|
| `articles` | **`article_id`**, **`version`**, `title`, `category`, `tags`, `url`, `updated_at`, `body` | Every version of every article |
| `kb_versions` | **`kb_version`**, `updated_at`, `source` | Every version of the whole KB. `source` is what caused it: `seed`, `manual edit` or a change id |
| `kb_version_changes` | **`kb_version`**, **`article_id`**, `article_version` | Which articles changed in each KB version. An empty `article_version` means deleted |
| `product_changes` | **`change_id`**, `source`, `published_at`, `title`, `change_type`, `plans_affected`, `description` | Changes from the changelog, a reviewer or a gap |
| `proposals` | **`change_id`**, `status`, `conflict`, `trigger`, `rationale`, `items`, `updated_at` | One proposal per change. `items` holds the article edits as JSON |
| `gaps` | **`gap_id`**, `created_at`, `description`, `article_ids`, `status` | Missing answers and contradictions, active or resolved. Approving a fix doesn't close the gap: a person clicks **Mark as Resolved** |
| `feedback` | **`id`**, `agent`, `preference`, `created_at` | Learned preferences of each agent |
| `chat_threads` | **`thread_id`**, `kind`, `title`, `last_message_at`, `last_read_at`, `run_status`, `run_trigger` | The chat list: unread messages and run status |

## 3. Key decisions and trade-offs

### 3.1 Storage

**SQLite (app data):** no server to set up, so the app runs with one command, and transactions save a proposal's articles
fully or not at all. It allows one writer at a time, so in production I would use **Postgres**.

**Chroma (article search):** runs inside the app and saves to disk. It supports an HNSW index, so search stays fast with
1,000 articles, and metadata filtering, for example by category.

### 3.2 Chunking

**Recursive splitter:** the articles are short, so I kept it simple. Most articles fit in one chunk, and each chunk starts
with the article title, so it keeps its context.

**With longer, more complex articles:** semantic chunking (splitting where the topic changes) should be considered, if
the evaluation results support it.

### 3.3 Retrieval

**Hybrid search:** each query searches by meaning (Chroma) and by exact words (BM25), and takes the best passages from
each. Combining them is a good practice, and BM25 is fast and costs only compute, with no model call.

**What I didn't add:** cross-encoder reranking and graph RAG. Reranking adds latency and cost to every search, and graph
RAG adds a lot of complexity. With only 30 articles I couldn't prove that they improve the results, so I kept it simple.

### 3.4 Conflicts, gaps and auto-healing

The task asks to show that a proposal is outdated and to flag gaps. I went further and let the KB Editor start fixing
them by itself, because both become more frequent as usage grows.

- **Conflicts:** when an article changes under an open proposal, the reviewer doesn't have to cancel it and create a new
  one. The agent tells the reviewer what changed and updates the proposal, or asks if the fix isn't clear.
- **Gaps:** a gap doesn't wait for someone to pick it up. The agent starts on it right away and proposes a fix, or asks
  the reviewer for the missing facts.

In both cases, nothing is published until a person approves it. The trade-off is cost: every conflict and gap starts an
agent run.

### 3.5 Learning from feedback

Feedback becomes short written preferences, such as "keep titles short". They are saved per agent and added to its
prompt on every model call, so they apply from the next reply.

- **Reject with a reason:** the KB Editor fixes the proposal, and saves the general lesson if there is one.
- **Manual edit:** it compares the reviewer's version with its own and saves what the reviewer seems to prefer.
- **Approve:** it saves a preference only if it is clear and reusable.
- **Chat:** both agents save preferences the user states, such as "use short steps".

**Visible and editable:** an agent can learn the wrong lesson, so **Manage > Preferences** shows everything each agent
learned, and you can add, edit or delete it.

**Not per user:** users are not in the scope of the task, so everyone shares the same preferences. With users, each
preference would also be saved under a user id.

### 3.6 Model per task

| Task | Model | Why |
|---|---|---|
| Both agents, and summarizing | `gpt-5.6-luna` | Fast, cheap, and performed well on the tests and evaluations |
| Evaluation judge | `gpt-5.6-terra` | A different model from the agents, to reduce self-enhancement bias (a model scoring its own answers too high) |
| Embeddings | `text-embedding-3-small` | Cheap, and enough for 30 short articles |

**As the KB grows:** the agent models should be reconsidered based on the evaluation results. The judge should be chosen
on a bigger dataset, by its bias and standard deviation in the meta-evaluation.

### 3.7 Agent context

**Kept simple:** with 30 short articles, search results and full articles fit easily in the agent's context. Long chats
are summarized.

**With many articles:** when one question or change requires reading a lot of them, I would consider:

- **Subagents:** each one reads part of the articles and returns only the relevant findings, so the main agent's context
  stays clean.
- **A virtual file system (VFS):** the agents would save articles and notes as files and open only what they need,
  instead of keeping everything in the chat.

The trade-off is more model calls, latency and complexity.

### 3.8 Security

**What is in place:** secrets stay in `.env`, the app is only reachable from your own machine, user input is validated,
and nothing an agent writes is published until a person approves it.

**What I gave up:** login, and inbound and outbound guardrails. They are outside the task's scope.

## 4. Error handling

| What fails | What the system does | What the user sees |
|---|---|---|
| Model call | Retries it automatically. If it still fails, the agent run fails | Nothing, if a retry works |
| Agent run | Keeps the chat and marks the run as failed | "Couldn't finish" in the chat, with **Try Again**, which continues from the last saved step |
| Saving articles | Saves all the changes or none. The live articles stay as they were | "Not saved", with the reason. The proposal stays open |
| Bad changelog row | Skips it, logs it, and continues with the other rows | Nothing, only the log |
| App crash | Data is on disk. On the next start, unfinished runs are marked as failed | The same **Try Again** |

When a tool fails, the agent gets the reason and whether a retry can help, so it can fix its request or tell the user what
is missing.

## 5. Evaluation

I chose to evaluate retrieval and generation as separate components, so a bad score shows which part to fix. A third
evaluation checks the judge itself. All three run on a separate test KB of 31 articles, not on the app's data.

### 5.1 Retrieval

- **Input:** 10 questions, each with the articles that help answer it.
- **Flow:** run the app's hybrid search on each question for k = 1, 2, 3, 5 and 8, and compare the articles found with the
  expected ones. No LLM judge is needed.

| Metric | What it measures | k=1 | k=2 | k=3 | k=5 | k=8 |
|---|---|---|---|---|---|---|
| Precision@k | How many of the retrieved articles are relevant | 0.95 | 0.75 | 0.61 | 0.46 | 0.30 |
| Recall@k | How many of the relevant articles were retrieved | 0.58 | 0.78 | 0.85 | 0.92 | 0.94 |

### 5.2 Generation (Support Assistant)

- **Input:** 17 questions with an expected answer: 11 regular, 3 where articles contradict each other, and 3 the KB can't
  answer.
- **Flow:** the real agent answers each question in a new chat. An LLM judge gets the question, the answer, the expected
  answer and the articles the agent read, and reports what it sees. Code turns that into scores.

| Metric | What it measures | Scale | Score |
|---|---|---|---|
| Faithfulness | Share of the answer's facts that the articles support | 0–1 | 1.00 |
| Answer relevancy | Does it answer exactly what was asked, without extra details | 1–3 | 2.71 |
| Contradiction identification | Reports a contradiction when there is one, and only then | 0 or 1 | 1.00 |
| Abstention accuracy | Says "I don't know" when the KB has no answer, and only then | 0 or 1 | 1.00 |
| Citations | Links at least one article, and only articles it read (checked by code, not by the judge) | 0 or 1 | 1.00 |

### 5.3 Meta-evaluation (the judge)

A judge that isn't evaluated might be biased or unstable, and then its scores can't be trusted.

- **Input:** 25 saved answers, each with reference scores. Most are correct, and some are wrong on purpose, such as an
  invented fact, a missed contradiction or an off-topic answer, to check that the judge catches them.
- **Flow:** the judge scores the same answers in 3 rounds, and its scores are compared with the reference scores and with
  each other.

| Metric | What it measures | Answer relevancy | Faithfulness, contradiction and abstention |
|---|---|---|---|
| Bias (MAE) | Average distance between the judge's score and the reference score | 0.13 | 0 |
| Stability (SD) | How much the judge's score changes between rounds | 0.12 | 0 |

For both, lower is better. Citations aren't included, because code checks them, not the judge.

## 6. Scale: 1,000 articles and 50 changes a week

**What I would improve:**

- **Retrieval:** with more articles, the right one is harder to find. Merging the two rankings with reciprocal rank fusion
  (RRF) and adding a reranker might give better results.
- **App data:** move from SQLite to Postgres, which supports many writers at once.
- **Vector search:** tune Chroma's HNSW index to keep search fast and accurate.

**What already holds at scale:**

- **Gaps and contradictions are handled automatically:** more articles mean more of both. The Support Assistant reports
  them while answering, and the KB Editor proposes a fix or asks the reviewer for the missing facts.
- **Conflicts between proposals heal automatically:** more changes mean more proposals that edit the same article. The KB
  Editor updates the outdated proposal or asks, so the reviewer doesn't start over.
- **Changes run in the background, each in its own chat:** they don't wait for each other or mix context, so many can be
  processed in parallel.

## 7. What I added beyond the task

**Answers**

- **Contradictions:** when articles disagree, the Support Assistant shows both values and reports it, instead of picking one.
- **Known gaps:** it sees the open gaps of the articles it found, so it doesn't report the same gap again.
- **Answer preferences:** it also learns from the user, not only the KB Editor from the reviewer.

**Knowledge base updates**

- **Gaps start a fix:** the KB Editor proposes one, or asks the reviewer for the missing facts.
- **Outdated proposals are updated:** the KB Editor fixes them, instead of only showing a warning.
- **Chat with the KB Editor on the proposal page:** the reviewer can ask questions and request changes next to the proposal,
  and the agent updates it.
- **One proposal for several articles:** all the edits of a product change are reviewed and published together.

**UI**

- **Gaps page:** every gap with its status, affected articles, chat and proposal.
- **Preferences page:** see, add, edit and delete what each agent learned.
- **Article search:** the library uses the same hybrid search as the agents, by meaning and by exact words.
- **Article page:** shows the open gaps and proposals of the article.
- **Unread messages:** show the reviewer which chats need attention.
- **Thumbs up or down:** on every agent reply. It is only written to the log for now.

**Evaluation**

- **Retrieval evaluation:** scores the search separately from the answers.
- **Meta-evaluation:** checks that the judge itself is accurate and stable.

## 8. What I left out, and what comes next

### 8.1 What I left out, and the limitations

**Left out**

- **Login and guardrails:** outside the task's scope.
- **Reranking and graph RAG:** they add latency, cost and complexity, and I couldn't prove a benefit with 30 articles.
- **Semantic chunking:** the articles are short, and most fit in one chunk.
- **Subagents and a virtual file system:** 30 short articles fit easily in the agent's context.

**Limitations**

- **Storage:** SQLite allows one writer at a time, so it isn't suited to many people working at once.
- **Chunking:** the splitter cuts by length, not by topic, so long articles may be split in the middle of an idea.
- **Shared preferences:** without users, what one person teaches an agent affects everyone.
- **Cost:** every gap and conflict starts an agent run, so the cost grows with usage.
- **Security:** without login and guardrails, the app should only run on your own machine.

### 8.2 Areas to improve

**Reviewer's work**

- **Proposal review agent:** at scale the reviewer becomes the bottleneck, like approving PRs today. The reviewer could
  ask this agent to go over all open proposals, show where they conflict, and merge them into one request, so the
  reviewer makes one decision.
- **Article page assistant:** an agent on the article page that helps edit the article and answers questions about it.
- **Version rollback:** restore an earlier version of an article. Today you can only view it.
- **Edit protection:** if the reviewer edits a proposal while the agent is updating it, the agent can overwrite the edit.
  A version check on save would prevent it.

**Article quality**

- **KB linter:** an agent that runs daily, on demand and after each change, finds contradictions between articles and
  proposes a fix. Today most are found only when someone asks about them.
- **Writing style skill:** a skill built from the existing articles (tone, structure, style), which the KB Editor uses when
  it creates a new one.

**Evaluation and monitoring**

- **KB Editor evaluation:** today only answers and search are evaluated. I would also check that it finds the right
  articles and makes precise edits.
- **Observability:** Langfuse, to trace every agent run and track its cost and latency.
