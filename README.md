# Aobut Me AI Assistant

A portfolio chatbot that answers questions about my background, education,
skills, and projects using verified personal documents and read-only GitHub data.

[Live demo](https://about-fjarmula.vercel.app) ·
[Source code](https://github.com/fjarmula/about-me)

## Features

- A portrait of 38,000 dots that turns into the assistant's layers, a shape for the
  answer, or a timeline, built with Jinja2, CSS, WebGL, and vanilla JavaScript
- Gemini-powered structured routing and grounded responses
- Qdrant retrieval over PDF, Markdown, and plain-text knowledge files
- Focused similarity search for specific questions
- Broad MMR retrieval for lists, overviews, coursework, skills, and project summaries
- An overview of the public projects, read from GitHub in one go before the model starts
- Read-only GitHub MCP integration for code, dependencies, and older activity
- Markdown response rendering with a line that says where the answer came from
- Lazy AI imports for faster serverless page loads
- Local Qdrant storage during development and hosted Qdrant in production

## How It Works

Every question is classified before an external knowledge source is accessed:

```text
Question
   │
   ▼
Structured router
   ├── general  ──────────────► Gemini only
   ├── profile  ──────────────► Qdrant
   ├── github   ──────────────► GitHub
   └── combined ──────────────► Qdrant + GitHub
```

Profile and combined routes also receive a retrieval mode:

- `focused` uses top-k similarity search for a specific fact.
- `broad` uses Maximum Marginal Relevance to retrieve a more diverse context.

GitHub is read in two ways:

- An overview of the public projects comes first: descriptions, dates, READMEs, file
  names and the latest commits. About 35 small requests to GitHub's REST API run at the
  same time as the search in the notes and take 1 to 2 s. The projects that the question
  names are given in more detail. The overview is kept for five minutes.
- Only what the overview lacks, such as source code, is looked up by the model through
  GitHub MCP. All lookups of a question share one connection, which is opened while the
  overview is read and closed when the question ends or is cancelled.

With the overview at hand, project questions are answered at a low thinking level
(`GEMINI_PROJECT_THINKING`). The other questions use the model's default.

The line under an answer names a source only when information from it contributes to
the answer.

## When Something Fails

The time limits are in [`app/core/config.py`](app/core/config.py).

- If the router fails or takes more than 10 s, both sources are read.
- If a source fails or takes too long, the assistant answers with the other one and is
  told that the source could not be read, so that it does not claim that the
  information does not exist. Documents and loading the GitHub tools have 10 s each,
  and so does every GitHub tool call.
- The overview of the projects has 5 s. Without it, the model looks everything up; when
  only a part of it is missing, the model is told which and it is read again after 30 s.
- If the overview or GitHub's tools cannot be loaded, the next attempt is made after 30 s.
- An answer that takes more than 60 s ends with status 504. A provider quota error is
  status 429.
- A message from a visitor can be 4,000 characters long. Earlier messages of the
  conversation can be 20,000 and are shortened to 4,000 for the model.

## The Page

The same dots show four things: the portrait, the assistant taken apart (router,
documents and GitHub), a shape for a few known topics, and the timeline that appears on
scroll. The approved design is kept as a single file in
[`docs/design/portrait-timeline.html`](docs/design/portrait-timeline.html).

There is no build step. `public/chat.js` runs the conversation and imports the modules
in `public/js/`; the template gives each of them the app version, so raise `VERSION` in
`app/core/config.py` when a file in `public/` changes.

- The page reads `POST /chat/stream` and moves the dots as each step is reported. If
  the endpoint is missing, it uses `POST /chat` and shows only the sources the answer
  names. An answer is always shown as soon as it arrives; the dots catch up.
- To change the timeline, edit the list in `app/templates/index.html`. `data-time` is
  the distance from now and `data-x` runs from physics (left) to software (right); keep
  `data-x` smaller than `data-time`, so that the step stays inside the cone.
- `public/portrait-tone.png` is the portrait as a tone map: grey is empty, lighter is
  shirt, darker is face and hair.
- The fonts are self-hosted subsets under the SIL Open Font License; see
  [`public/fonts/LICENSE.txt`](public/fonts/LICENSE.txt).

## Technology Stack

- Python 3.12
- FastAPI and Jinja2
- LangChain and LangGraph
- Google Gemini
- Qdrant
- GitHub MCP
- Pydantic
- Vanilla JavaScript and CSS
- Vercel

## Project Structure

```text
.
├── app/
│   ├── main.py              # FastAPI entry point, home page, static files
│   ├── api/
│   │   ├── chat.py          # /chat, /chat/stream and error mapping
│   │   └── schemas.py       # Request, response and stream events
│   ├── assistant/
│   │   ├── agent.py         # Answer generation, whole or step by step
│   │   ├── models.py        # Gemini models
│   │   ├── prompts.py       # Prompt loading and message building
│   │   ├── routing.py       # Route and retrieval-mode classification
│   │   ├── steps.py         # Progress reports
│   │   └── types.py         # Types of the assistant and its errors
│   ├── sources/
│   │   ├── documents.py     # Qdrant storage and focused/broad retrieval
│   │   ├── github.py        # Restricted read-only GitHub tools, one connection
│   │   ├── projects.py      # Overview of the public projects, read in advance
│   │   └── types.py         # Types shared with the layers above
│   ├── core/config.py       # Application defaults and environment variables
│   ├── markdown_renderer.py # Safe response rendering
│   ├── ingest.py            # Offline knowledge ingestion command
│   └── templates/index.html
├── knowledge/               # Private source documents; ignored by Git
├── docs/design/             # The approved design as a single page
├── public/
│   ├── chat.js              # The conversation, the question field and the scroll
│   ├── js/                  # Dots, shapes, layers, timeline and the server client
│   ├── fonts/               # Self-hosted fonts and their licence
│   └── styles.css
├── tests/                   # Offline unit tests
├── evals/                   # Real questions that measure the answers, run by hand
├── prompts/
│   ├── ROUTER_PROMPT.md
│   └── SYSTEM_PROMPT.md
└── pyproject.toml
```

Imports between the packages in `app/` go one way: `api` → `assistant` → `sources` → `core`.

## Local Setup

Install [uv](https://docs.astral.sh/uv/), clone the repository, and install the
dependencies:

```bash
git clone https://github.com/fjarmula/about-me.git
cd about-me
uv sync
cp .env.example .env
```

Add the credentials required by the integrations you want to use:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GITHUB_PERSONAL_ACCESS_TOKEN=your_read_only_github_token

# Required only when using hosted Qdrant
QDRANT_URL=https://your-cluster.qdrant.io
QDRANT_API_KEY=your_qdrant_api_key
```

`GEMINI_API_KEY` is required for chat and document embeddings. GitHub and hosted
Qdrant credentials are optional during local development.

Non-secret defaults—including model names, local paths, collection names, retrieval
sizes, and the allowed GitHub username—are defined in
[`app/core/config.py`](app/core/config.py).

## Add Knowledge

Place personal knowledge files in `knowledge/`:

```text
knowledge/
├── profile.md
├── education.md
├── skills.md
├── projects.md
└── resume.pdf
```

Supported formats are PDF, Markdown, and UTF-8 plain text. The directory contents are
ignored by Git so private documents are not published accidentally.

Build or replace the Qdrant collection:

```bash
uv run python -m app.ingest
```

Ingestion uses deterministic chunk IDs and preserves file, type, page, and chunk
position metadata. Gemini embeddings are generated in rate-limit-aware batches.
Temporary quota limits are retried automatically.

The site keeps reading the old notes while new ones are uploaded. The chunks go into a
new collection, its number of points is checked, and then the Qdrant alias
`about_me_documents` is switched to it in one step. Only then is the old collection
deleted. If something fails before the switch, the new collection is removed and the
old notes stay in use.

An index built by an earlier version is a plain collection with the alias's name. The
first run has to delete it just before it can create the alias, after the new
collection is complete. This happens once, and for that moment the site finds no notes.
If creating the alias fails then, the new collection is kept: run the command again.
The spare collection, named `about_me_documents_` and random characters, can be
deleted afterwards.

Without `QDRANT_URL`, the collection is stored locally in `data/qdrant/`. When hosted
Qdrant credentials are present, the same command indexes the remote collection.

## Run the Application

```bash
uv run uvicorn app.main:app --reload --port 5001
```

Open [http://127.0.0.1:5001](http://127.0.0.1:5001).

To emulate Vercel locally:

```bash
npx vercel dev
```

## Run Tests

The test suite uses Python's standard library and does not call Gemini, GitHub, or a
real Qdrant service. GitHub Actions runs these commands on every pull request and on
every push to `main`:

```bash
uv sync --locked
uv run ruff check
uv run ruff format --check
uv run python -m unittest discover
```

`uv run ruff check --fix` and `uv run ruff format` fix most findings.

Tests cover routing, focused and broad retrieval, ingestion metadata, Markdown
discovery, deterministic IDs, quota retries, replacement of the notes, time limits, which
GitHub repositories can be read, and answers while a source is unavailable.

## Measure the Answers

Unit tests use a fake model, so they cannot tell whether the answers are good. `evals/`
asks a running site the 36 questions in [`evals/questions.toml`](evals/questions.toml)
three times each and reports on correctness, form, speed and which questions are
unstable. Run it by hand, before and after a change to the assistant. It is not part of
the automatic checks, because it uses quota that is shared with the live site.

With the site running on port 5001:

```bash
uv run --env-file .env python -m evals --label "my change" --save evals/my-change --compare evals/baseline.json
```

This takes about five minutes, prints the report and writes `evals/my-change.md` and
`evals/my-change.json`. [`evals/baseline.md`](evals/baseline.md) is the report before the
answers were reworked.

- `--url https://...` asks another address, such as a preview. For a protected Vercel
  preview, set `VERCEL_AUTOMATION_BYPASS_SECRET`.
- `--only study job --rounds 1` tries a few questions without spending much quota.
- `--from evals/my-change.json` applies changed rules to saved answers without asking
  again. Add `--rejudge` to judge them again too.

Plain rules check facts, sources, length and language. Gemini judges only what rules
cannot: whether an answer is direct, supported and useful, on the scale printed in every
report. The model gives its reasons, but it is the same model that writes the answers and
it varies, so read the answers behind a changed verdict before trusting it. Repository
names and dates for "latest" and "this month" come from GitHub's public API at run time.

Reports are public. Email addresses, phone numbers and links to repositories that are not
public are removed before anything is saved, but read a report before committing it.

## API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Render the page |
| `POST` | `/chat` | Submit a message and recent conversation history |
| `POST` | `/chat/stream` | Same request, but each step is reported as it happens |
| `GET` | `/docs` | Open the generated Swagger UI |

Example request:

```bash
curl -X POST http://127.0.0.1:5001/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"What projects has Filip worked on?","history":[]}'
```

`/chat/stream` returns `application/x-ndjson`, one JSON object per line:

```json
{"type":"route","route":"combined"}
{"type":"source","kind":"documents","state":"reading"}
{"type":"source","kind":"documents","state":"done"}
{"type":"source","kind":"github","state":"reading"}
{"type":"source","kind":"github","state":"done"}
{"type":"answer","reply":"...","reply_html":"...","sources":[{"kind":"github","label":"GitHub search"}]}
```

- A stream ends with exactly one `answer` or `error`, for example
  `{"type":"error","status":429,"detail":"..."}`. Once the stream has started, the HTTP
  status stays 200 and errors carry the status `/chat` would have returned.
- `done` means that reading has ended, not that it found something. The `sources` of the
  answer name what was actually used.
- In `combined`, both sources are read at the same time, so their events can overlap.
- `github` can go through `reading` and `done` more than once: first for the overview of
  the projects, then for each round of lookups. A source that is not read is never sent.

## GitHub Safety

The GitHub integration is intentionally constrained:

- Requests the official MCP `repos` toolset in read-only mode.
- Exposes only an allowlist of repository-reading tools.
- Chooses the repository owner itself, ignoring the one the model sends, and limits
  search queries the same way: to the configured portfolio username and to the projects
  listed in `SHARED_REPOSITORIES`. These are public projects built with a friend; no
  other repository of their organisation can be read.
- Drops search results from any other repository.
- Reads the overview only from the username's public repositories and the shared ones,
  checks each again before using it, follows no redirect, and gives it to the model
  marked as untrusted data.
- Does not expose issue, pull-request, workflow, or repository mutation tools.

Use a fine-grained, read-only GitHub personal access token. The `eigen-devs`
organisation only accepts tokens that last at most 366 days; with a longer one, only
code search works for the shared projects. Forks should update `GITHUB_USERNAME` and
`SHARED_REPOSITORIES` in `app/core/config.py`.

## Deploy to Vercel

Connect the repository to Vercel and configure these production environment variables:

```text
GEMINI_API_KEY
GITHUB_PERSONAL_ACCESS_TOKEN
QDRANT_URL
QDRANT_API_KEY
```

Vercel requires hosted Qdrant because its function filesystem is not persistent. Run
the ingestion command locally with the hosted Qdrant variables before deployment or
whenever knowledge files change.

The homepage keeps heavy AI dependencies lazily loaded, reducing Python serverless
cold-start time. The first chat request after a cold start can still take longer while
the agent integrations initialize.

## Privacy

- `.env`, knowledge documents, and local Qdrant data are excluded by `.gitignore`.
- Retrieved filenames are retained internally for future citations but are not exposed
  on the page.
- Repository content and document text are treated as untrusted evidence and cannot
  override the assistant's system instructions.
