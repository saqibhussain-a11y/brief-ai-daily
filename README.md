# daily-ai-brief

An automated daily briefing. Every day at **07:00 PKT (02:00 UTC)** a GitHub Actions workflow:

1. fetches the last 24 hours of AI news and security news from public sources,
2. dedupes, filters and caps them in plain code (no LLM spend on noise),
3. sends **one batched request per section** to an LLM for ranking, 2-sentence summaries and categories,
4. writes `data/YYYY-MM-DD.json` + `data/index.json`,
5. republishes a static dashboard (`dashboard/`) and the data to GitHub Pages.

```
collectors/ → processing.py → summarize.py (LLM, with heuristic fallback) → store.py → dashboard/
```

> **GitHub cron can run late.** Scheduled workflows are queued on shared infrastructure and routinely start
> 5–30+ minutes after the nominal time (more under load, and GitHub may drop runs when it is very busy).
> The brief's window is "the 24 hours before the run starts", so a late start only shifts the window slightly.
> You can always re-run from the Actions tab with **Run workflow**.

## Sources and what actually works

Every endpoint was probed from a normal home connection before any code was written (Dec 2026).

| Source | Method | Notes |
|---|---|---|
| OpenAI | RSS `openai.com/news/rss.xml` | works |
| Google DeepMind | RSS `deepmind.google/blog/rss.xml` | works |
| Hugging Face blog | RSS `huggingface.co/blog/feed.xml` | works |
| **Anthropic** | **HTML scrape** of `anthropic.com/news` | No feed exists: `/news/rss.xml` and `/rss.xml` both 404. Parsed with BeautifulSoup (title, blurb, date). **Dates are day-only**, so the window is applied by calendar day. If the layout changes, the collector raises and the source shows as failed in the dashboard banner instead of silently returning nothing. |
| **Meta AI** | **HTML scrape** of `ai.meta.com/blog/` | `/blog/rss/` returns an HTML page, not a feed. Class names are obfuscated, so the parser anchors on post URLs and the first date after each. Day-only dates. Meta posts infrequently, so most days contribute nothing. |
| Hacker News | Firebase API | top 150 stories fetched concurrently, `min_score: 50`, then keyword filter |
| arXiv cs.AI / cs.LG | arXiv API with a `submittedDate` range | capped at 300 fetched, keyword-filtered, then capped again (`arxiv_max_items`). Papers also on HF Daily Papers get their upvotes as a popularity signal after dedupe |
| HF Daily Papers | `huggingface.co/api/daily_papers` | works, `min_upvotes: 5` |
| Reddit r/MachineLearning | public `top.json` | **blocked (403) from my machine and likely from GitHub runners.** Wrapped so failure is only a warning, shown as a quiet "optional source" note on the dashboard. Disable with `enabled: false` in `config.yaml`. |
| NVD CVE API 2.0 | `lastModStartDate/EndDate`, paginated | works. Without `NVD_API_KEY` it sleeps 6.5 s between pages and backs off on 403/429. Only CVSS ≥ 7.0 reach the LLM (KEV always does). CVEs that were merely *re-analysed* in the window are down-ranked. |
| CISA KEV | JSON feed | works. Entries added in the window are always `critical`. Day-only dates. |
| GitHub Security Advisories | REST `/advisories` (reviewed) | works; `GITHUB_TOKEN` optional (the workflow passes the built-in one) |
| BleepingComputer, The Hacker News | RSS | work |

Weekends are quiet: arXiv, GHSA and CISA publish little then, so Sunday/Monday briefs can be short.
That is expected, not a bug.

## Local setup

Requires **Python 3.11+**.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # fill in what you need (nothing is required for --dry-run)
export PYTHONPATH=src         # or: pip install -e . after adding a build backend

python -m brief.main --dry-run          # full pipeline, heuristics only, writes nothing, costs nothing
python -m brief.main --no-llm           # same, but writes data/ (empty summaries) so you can test the dashboard
python -m brief.main                    # real run with the LLM
python -m brief.main --date 2026-12-19  # window ending 02:00 UTC that day (HN can't be backfilled)
python -m brief.main --window-hours 96  # widen the window (handy on quiet weekends)
python -m pytest                        # unit tests, no network
```

Preview the dashboard (needs at least one data file):

```bash
python -m http.server 8000      # from the repo root
# open http://localhost:8000/dashboard/   (it falls back from ./data/ to ../data/)
```

Exit codes: `0` ok · `1` nothing at all could be collected · `2` nothing could be saved.
Partial source failures never fail the run; they are recorded in `source_status` and shown as a banner.

## Getting keys

| Variable | Needed? | How |
|---|---|---|
| `LLM_PROVIDER` | for LLM runs | `bedrock` or `groq` |
| `LLM_MODEL` | for LLM runs | A model ID valid for your provider. **Never hardcoded**: look it up in the provider console. |
| `GROQ_API_KEY` | if Groq | <https://console.groq.com/keys> |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` | if Bedrock | IAM user (policy below). Create a key under *IAM → Users → Security credentials*. |
| `NVD_API_KEY` | optional | <https://nvd.nist.gov/developers/request-an-api-key> (free, 10× the rate limit) |
| `GITHUB_TOKEN` | optional locally | Any fine-grained PAT with no extra scopes raises the advisories rate limit. In Actions the built-in token is used automatically. |

### Switching providers

Change `LLM_PROVIDER` and `LLM_MODEL` (and the matching credentials). Nothing else.
If the LLM is unreachable or returns unusable output twice, the run still publishes: heuristic ordering,
empty summaries (the dashboard shows the source snippet instead) and a banner saying summaries are missing.

- **Groq** free tiers have small per-minute token limits. In `config.yaml` set `llm.chunk_size` to ~25–30 and
  `llm.sleep_between_calls` to ~10. Sections are then processed in chunks, followed by one small call that picks the
  top 5 and writes the overview. 429s are retried using the `retry-after` header.
- **Bedrock** can take a whole section (≤80 items) in one call; `llm.max_tokens` is 16000.

### Bedrock: minimal IAM policy and model access

1. **Enable model access** in the Bedrock console (*Bedrock → Model access → Manage*) for the model you chose, in
   the same region as `AWS_REGION`. Without this, calls fail with `AccessDeniedException`.
2. Attach a policy that only allows invoking that one model:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
    "Resource": "arn:aws:bedrock:REGION::foundation-model/YOUR_MODEL_ID"
  }]
}
```

The Converse API is authorised by `bedrock:InvokeModel`. If `LLM_MODEL` is a cross-region **inference profile**
(IDs that start with `us.`, `eu.`, …), also allow
`arn:aws:bedrock:REGION:ACCOUNT_ID:inference-profile/YOUR_PROFILE_ID`, and allow the underlying
`foundation-model/BASE_MODEL_ID` in every region the profile routes to (`arn:aws:bedrock:*::foundation-model/BASE_MODEL_ID`).

## How the LLM step stays honest

- The prompt forbids inventing facts, versions or CVE details and only supplies titles and trimmed snippets.
- Item URLs, source links, CVE ids, CVSS and KEV flags come from the collected data, **never from model output**.
- Output is validated (pydantic): unknown/duplicate ids dropped, invalid categories become `other`,
  scores clamped to 1–10, `top_picks` filtered to real ids. KEV items are forced to `critical`.
- Malformed JSON is retried once; after that the section falls back to heuristic order.
- Token usage per run is logged (`LLM usage: N calls, X input tokens, Y output tokens`).

## Configuration

Everything tunable lives in `config.yaml`: window length, per-section caps (`limits`), keywords, thresholds,
source toggles, and LLM chunking. Secrets only come from the environment.

## Adding a new source

1. **RSS/Atom feed**: add an entry under `sources.ai` or `sources.security` in `config.yaml`:
   ```yaml
   my_blog:
     enabled: true
     kind: rss
     name: My Blog
     url: https://example.com/feed.xml
   ```
   RSS sources are treated as curated (they bypass the AI keyword filter). Done.
2. **Anything else**: create `src/brief/collectors/my_source.py` with a class that subclasses `Collector`, implements
   `fetch() -> list[Item]` (return items of any age; processing applies the window), and register it in
   `REGISTRY` in `collectors/__init__.py`. Then reference it with `kind: my_kind` in `config.yaml`.
   Use `self.get()` / `self.session` for HTTP (shared User-Agent, timeout, retries), set `date_only=True` if the
   source gives no time of day, and `optional: true` in config if its failures should only warn.
   Add a fixture and a parser test in `tests/test_parsers.py`.

## Deploying on GitHub

1. Create a repository and push this project (`git remote add origin … && git push -u origin main`).
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
3. **Settings → Secrets and variables → Actions → New repository secret**: `LLM_PROVIDER`, `LLM_MODEL`, and either
   `GROQ_API_KEY` or `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY` + `AWS_REGION`; optionally `NVD_API_KEY`.
4. **Settings → Actions → General → Workflow permissions**: allow read and write (the workflow also declares
   `contents: write`). If `main` is branch-protected, allow the Actions bot to push, or the data-commit step will fail.
5. **Actions → Daily brief → Run workflow** once to generate the first brief and publish the site.
6. If the repo is private, Pages availability depends on your GitHub plan.

The site is served at `https://<user>.github.io/<repo>/`.

## Data format

`data/YYYY-MM-DD.json`:

```
{ date, generated_at, window_start, window_end, provider, model,
  source_status: { <source>: { name, section, ok, count, optional, error? } },
  ai:       { overview, top_picks: [ids], items: [...] },
  security: { overview, top_picks: [ids], items: [...] } }
```

An existing day that has items is never overwritten by an empty result. `data/index.json` is rebuilt from the
files on disk (newest first), so it can't drift.

## Known limitations

- Anthropic/Meta are scraped: they will need attention if those sites change layout (the dashboard banner tells you).
- A story dated "yesterday" from a day-only source can appear in two consecutive briefs near the window edge.
- Reddit is probably unreachable from GitHub-hosted runners.
