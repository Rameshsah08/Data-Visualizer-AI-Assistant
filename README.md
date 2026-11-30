# Data-Visualizer-AI-Assistant

A chat-based data analyst that runs on your own computer. You ask a question in plain English. The assistant writes Python, runs it safely on a copy of your data, and answers with a chart and the code behind it. Every number in the answer is checked against evidence that the code produced.

It was built for the module FGCT6020 Artificial Intelligence and Creativity (UCA) as a tool for turning a dataset into a story that a reader can check.

![Overview of AI_Data_assistant](docs/images/overview.png)

## Why this project exists

Language models write fluent text, but they can invent numbers. This project is built on one rule: **the code owns the facts, the model owns the wording, and the person owns the judgement.**

- The model never calculates. It writes Python, and a sandbox runs it.
- Each result is stored as numbered evidence (E1, E2 and so on).
- A checker compares every number in the final answer with that evidence, and asks the model to rewrite the answer if something does not match.
- Opinions must start with "Interpretation:", so they stay separate from checked facts.

## Screenshots

| Cleaning by chat | An answer with evidence tags |
|---|---|
| ![Cleaning](docs/images/screenshot_cleaning.png) | ![Answer](docs/images/screenshot_answer.png) |

| Data quality page | Connections |
|---|---|
| ![Data](docs/images/screenshot_data.png) | ![Connections](docs/images/screenshot_connections.png) |

![APIs page](docs/images/screenshot_apis.png)

## Features

- **Chat workspace.** Attach CSV, TSV, Excel or JSON files, use suggested questions, and switch between Analyze and Clean.
- **Python, not SQL.** pandas, NumPy, matplotlib, seaborn and scipy run in a sandboxed worker. The app never builds SQL text.
- **Evidence and checking.** Numbers are tagged `[E1]`, `[E2]`... and verified (1% tolerance, up to two rewrites).
- **Connections.** PostgreSQL, MySQL/MariaDB, SQLite, Snowflake and Google BigQuery. Browse tables and load them into pandas.
- **Integrations.** Google Sheets (shared link) and CSV from a URL.
- **APIs page.** Load data from almost any web API (details below).
- **Library.** Chats, dataset snapshots, charts and code are saved on your computer. You can search, pin, rename, export and re-run saved code.
- **Explore, Data and Export pages.** A dashboard, a data-quality view with undo, and export to CSV, Excel, the Library or a database (only after a preview and your approval).

### The API system

| Area | What is supported |
|---|---|
| Sign-in | None, API key (header, query or cookie), bearer or "Scheme token", basic, digest, OAuth 2.0 (client credentials, password, refresh token), log in first then use the token |
| Requests | GET or POST, custom headers and parameters, secret headers, JSON, form, text and GraphQL bodies |
| Answers | JSON, NDJSON, CSV, XML, HTML tables, columns-of-lists JSON, with records found automatically or by path |
| Paging | Page number, offset, cursor, next link in the reply, Link header, with row and page limits |
| Safety | Secrets stay in memory only. Private and local addresses are blocked unless you tick a box. Cloud metadata addresses are always blocked. Secrets go over https only. Redirects never leave the site. 25 MB size limit. Retries with back-off. Error messages never contain a URL or secret |
| Not supported | Browser-based OAuth sign-in (paste the token instead), AWS request signing, client certificates, JavaScript-built pages, write requests (PUT, PATCH, DELETE) |

![API evaluation results](docs/images/figure_api.png)

## Architecture

The diagram below shows how a question travels through the system.

```mermaid
flowchart LR
    U[Person] --> UI[Streamlit interface<br/>Chat, Library, Connections,<br/>APIs, Data, Explore, Export]
    UI --> DS[Data sources<br/>files, databases, Sheets, URLs, APIs]
    DS --> DF[(pandas DataFrame)]
    UI --> AG[Agent<br/>tool-calling loop]
    AG <--> LLM[Local model<br/>Qwen2.5 3B via Ollama]
    AG --> TL[Tools]
    TL --> PY[run_python]
    PY --> CK[AST code checker]
    CK --> WK[Isolated worker<br/>30 s limit, audit hook]
    WK --> DF
    WK --> EV[Evidence registry<br/>E1, E2, ...]
    EV --> VF[verify_story<br/>checks every number]
    LLM --> VF
    VF --> UI
    SEC[SecretStore and canary check] -. keeps secrets away from .-> LLM
    LIB[(Library on disk)] <--> UI
```

![Answer pipeline](docs/images/pipeline.png)

### How an answer is made

1. The person asks a question. The agent sends it, with the list of tools, to the local model.
2. The model calls `run_python` with some code.
3. The AST checker reads the code and refuses anything unsafe (imports, file access, dynamic code, double-underscore tricks).
4. An isolated worker process runs the code on a copy of the data, with a time limit.
5. Each result is stored as evidence (E1, E2...).
6. The model writes the answer using only those numbers, adding a tag to each sentence that contains one.
7. `verify_story` checks every number against the tagged evidence. If something does not match, the model is asked to rewrite.
8. The interface shows the answer, chart, code and evidence.

### Project layout

```
streamlit_app.py                 entry point
ai_data_assistant/
  config.py                      names and pages
  ui/                            shell, state, theme, data picker, pages/
  ai/                            agent, tools, story and cleaning chats
  engine/                        Python sandbox (AST check + isolated worker)
  core/                          session, cleaning, evidence verification, insights, secrets
  data/                          files, API client, saving
  connectors/                    connector registry and SQLAlchemy engines
  library/                       Library store and saved connection names
evaluation/                      scripts that produce the results in the portfolio
tests/                           pytest suite
sample_data/                     synthetic sales data
docker/, docker-compose.yml      optional local MySQL for development
docs/images/                     images used in this README
```

## What you need

| Tool | Why | Notes |
|---|---|---|
| Python 3 | Runs the app | Developed and tested with 3.13; other versions not tested |
| [Ollama](https://ollama.com) | Runs the language model locally | Default model `qwen2.5:3b` |
| Streamlit | The web interface | In `requirements.txt` |
| pandas, NumPy, scipy, matplotlib, seaborn, statsmodels, scikit-learn, openpyxl | Analysis and charts | In `requirements.txt` |
| Altair | Interactive charts on the Explore page | In `requirements.txt` |
| requests, lxml, defusedxml | API client and XML/HTML parsing | In `requirements.txt` |
| SQLAlchemy plus drivers (pymysql, psycopg2, Snowflake, BigQuery) | Database connections | In `requirements.txt` |
| openai (client library) | Talks to Ollama through its OpenAI-compatible interface | In `requirements.txt` |
| pytest | Automated tests | In `requirements.txt` |
| Docker (optional) | A local MySQL to try the connector | `docker compose up -d` |
| VS Code (optional) | Editing and running | See `RUN_IN_VSCODE.md` |

A computer with about 8 GB of memory is enough for the 3B model. The app works in English only.

## Getting started

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install the requirements
pip install -r requirements.txt

# 3. Install the local model (Ollama must be installed and running)
ollama pull qwen2.5:3b

# 4. Start the app
python -m streamlit run streamlit_app.py
```

Then open the address Streamlit prints (usually http://localhost:8501) and attach `sample_data/sample_sales.csv` to try it. Step-by-step help for VS Code is in `RUN_IN_VSCODE.md`.

To use another model or server, set environment variables before starting: `LLM_MODEL`, `LLM_BASE_URL` and `LLM_API_KEY`. Library files are stored in `~/.ai_data_assistant`; set `AI_DATA_ASSISTANT_HOME` to change this.

## Security

- Passwords and keys live in session memory only (`SecretStore`). They are never sent to the model, saved to the Library or written to `connections.json`.
- A canary check blocks any model request that contains a known secret, and error messages are redacted.
- Model-written code is checked before it runs and then runs in an isolated process with a time limit and an audit hook.
- Writing to a database only happens after a preview and your approval. Names are sanitised and inserts are parameterised.
- API replies are treated as data, never as instructions.
- Use a dedicated, least-privilege database account. The app cannot stop you from connecting with a powerful one.
- Python audit hooks are not a full security boundary. This design suits one person on their own computer. For shared hosting, run the sandbox inside a container.

## Testing and evaluation

Run the automated tests:

```bash
python -m pytest
```

In my environment 142 tests passed (the chart tests in `tests/test_insights_charts.py` also need Altair, which was not installed there).

Run the evaluation scripts from the project folder. The first six need no model:

```bash
python -m evaluation.eval_tasks       # E1 engine vs pandas on 20 questions
python -m evaluation.eval_verifier    # E2 number checker on planted errors
python -m evaluation.eval_sandbox     # E3 36 hostile snippets and 14 normal tasks
python -m evaluation.eval_secrets     # E4 do canary secrets leak anywhere?
python -m evaluation.eval_api         # E7 API system: 28 scenarios and 17 safety probes
python -m evaluation.make_figures     # draw the figures
python -m evaluation.eval_llm         # E6 the real model on the same 20 questions (needs Ollama)
```

Results are written to `evaluation/results/`.

| Experiment | Result |
|---|---|
| E1 Engine vs pandas | 20 of 20 matched; 4 of 4 charts drawn |
| E2 Number checker | All wrong numbers and missing tags flagged; 20 of 21 wrong tags flagged; no false alarms |
| E3 Sandbox | 36 of 36 hostile snippets stopped; 14 of 14 normal tasks ran |
| E4 Secrets | 17 of 17 checks passed |
| E7 API system | 28 of 28 scenarios passed; 17 of 17 probes handled; no secret in any message |
| E6 The language model | Not measured yet. Run `eval_llm` on your own computer |

![Checker results](docs/images/figure_verifier.png)

## Known limits

- The language model's own accuracy has not been measured (E6), and there has been no study with real users.
- The API client was tested against a local test server I wrote, not against live third-party services.
- The PostgreSQL, Snowflake and BigQuery connectors have not been tested on real servers.
- Reopening a chat restores the conversation and a snapshot of its data, but the model starts with no memory of it. Data above 300,000 rows is not snapshotted.
- Library files are stored as plain files on your computer.
- Small models sometimes do only part of a broad instruction, so check the change log and the Data page.

## Acknowledgements

Thanks to my module lead, Dr Ronald Mo, for the feedback that moved the project from data cleaning to storytelling. Sample data is synthetic. If you use the TMDB API, please follow its terms and credit TMDB as it requires.

# contact me
[![GitHub](https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/Rameshsah08)
[![Linkdln](https://img.shields.io/badge/LinkedIn-0077B5?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/feed/)
[![Gmail](https://img.shields.io/badge/Gmail-D14836?style=for-the-badge&logo=gmail&logoColor=white)](mailto:rameshk9271746@gmail.com)


---

## 🛡️ License

This project is licensed under the [MIT License](LICENSE). You are free to use, modify, and share this project with proper attribution.
