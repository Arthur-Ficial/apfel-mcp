# apfel-mcp

[![Version 0.2.1](https://img.shields.io/badge/version-0.2.1-blue)](https://github.com/Arthur-Ficial/apfel-mcp/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Website](https://img.shields.io/badge/web-apfel--mcp.franzai.com-16A34A)](https://apfel-mcp.franzai.com)
[![#agentswelcome](https://img.shields.io/badge/%23agentswelcome-PRs%20welcome-0066cc?style=for-the-badge&labelColor=0d1117&logo=probot&logoColor=white)](#contributing-new-mcps)

**apfel runs Apple's on-device model - it cannot reach the internet or read your files on its own.** apfel-mcp is five small tools that add web access and bounded, read-only local lookups. Each returns a result already trimmed to fit apfel's tiny **4096-token** context window (not truncated after the fact).

They are [MCP](https://modelcontextprotocol.io) servers: you attach one to apfel with `--mcp`, and the model calls it when it needs to.

## Which tool do I need?

| You want to... | Use | You give it | Note |
|---|---|---|---|
| Read a specific web page | `apfel-mcp-url-fetch` | a URL | article text, ads stripped |
| Search the web | `apfel-mcp-ddg-search` | a search query | experimental (DuckDuckGo scrape) |
| Ask a question that needs the web | `apfel-mcp-search-and-fetch` | a question | searches **and** reads, in one call - start here |
| Read a local text file | `apfel-mcp-fs` | a file path | read-only, no writing/deleting |
| Look up an installed manual page | `apfel-mcp-man` | a page name, optional section and find term | no network or arbitrary command execution |

Not sure? Use **`apfel-mcp-search-and-fetch`** - it covers most "look something up on the web and answer" needs in a single, token-cheap tool call.

## The five MCPs, in detail

- **`apfel-mcp-url-fetch`** — fetch a web page, extract the main article body via Readability, return clean markdown. Default ~4000 chars, hard cap 6000 chars (~1500 tokens). SSRF guards: `http`/`https` only, private-network blocklist, 10-second timeout, 2 MB download cap.
- **`apfel-mcp-ddg-search`** — DuckDuckGo web search, no API key required. Returns top 5 results in ~300 tokens. **Experimental, unofficial, scraping-based** — DuckDuckGo does not provide a public search API, so this uses their HTML endpoint. Expect occasional breakage. See [ddg-search caveats](#ddg-search-caveats).
- **`apfel-mcp-search-and-fetch`** — compound tool: search then fetch the top N results in a single tool call. Saves ~500 tokens of tool-call schema and conversation overhead versus calling search + fetch separately. Hard cap 5000 chars (~1250 tokens).
- **`apfel-mcp-fs`** — read a bounded slice of a local text file. **Read-only**: it cannot write, move, or delete anything. Path allowlist via `APFEL_MCP_FS_ROOTS` (defaults to the working directory); paths outside the roots and binary files are refused. Default ~4000 chars, hard cap 6000 chars. See [fs caveats](#fs-caveats).

- **`apfel-mcp-man`** — read a bounded excerpt of a local installed man page, or use optional `find` to locate matching passages in the full page. Default 2000 chars, hard cap 3000 chars. Requires a local `man` executable and installed pages. See [man caveats](#man-caveats).

## Why a separate repo

apfel itself ships `mcp/calculator/` and `mcp/http-test-server/` as **test fixtures** that exercise apfel's own MCP client. This repo is for **user-facing utility MCPs**: things real users want, maintained at their own cadence, with their own Python dep graph.

## Install

### Homebrew (recommended)

```bash
brew install Arthur-Ficial/tap/apfel-mcp
```

Installs five binaries to `/opt/homebrew/bin/`:

```
apfel-mcp-url-fetch
apfel-mcp-ddg-search
apfel-mcp-search-and-fetch
apfel-mcp-fs
apfel-mcp-man
```

### Pip

```bash
pip install apfel-mcp
```

Or from source:

```bash
git clone https://github.com/Arthur-Ficial/apfel-mcp.git
cd apfel-mcp
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

## Usage with apfel

```bash
# URL fetch
apfel --mcp $(which apfel-mcp-url-fetch) "Summarize https://www.apple.com/newsroom/ in 3 bullets"

# DDG search
apfel --mcp $(which apfel-mcp-ddg-search) "Search for Swift 7 release notes"

# Compound (one tool call, one answer)
apfel --mcp $(which apfel-mcp-search-and-fetch) "What did Apple announce this week?"
```

Read a local file (authorize a directory with `APFEL_MCP_FS_ROOTS`):

```bash
APFEL_MCP_FS_ROOTS="$HOME/Downloads" apfel --mcp $(which apfel-mcp-fs) "Read ~/Downloads/app.log and tell me what failed"
```

Read a local manual page:

```bash
apfel --mcp $(which apfel-mcp-man) "Which ls flag sorts by file size? Search its manual for -S."
```

All three web tools attached in chat mode:

```bash
apfel --mcp $(which apfel-mcp-url-fetch) \
      --mcp $(which apfel-mcp-ddg-search) \
      --mcp $(which apfel-mcp-search-and-fetch) \
      --context-strategy sliding-window \
      --context-max-turns 4 \
      --chat
```

The `sliding-window` strategy is recommended because these tools return a lot of text relative to apfel's 4096-token context — a long session without windowing will overflow.

## ddg-search caveats

DuckDuckGo **does not provide a public web-search API**. The Instant Answer API at `api.duckduckgo.com` returns only the summary box at the top of a DDG page, not the 10-blue-links results. The only way to get real search results programmatically is to scrape their HTML endpoint (`html.duckduckgo.com/html`), which DDG's Terms of Service gently discourage.

`apfel-mcp-ddg-search` uses the [`ddgs`](https://pypi.org/project/ddgs/) Python library, which handles the HTML scraping, bot-challenge detection, and URL unwrapping. This approach is:

- **Unofficial** — not endorsed by or affiliated with DuckDuckGo
- **Fragile** — DDG changes their HTML layout from time to time, which breaks scrapers
- **Rate-limited** — DDG detects and blocks automated traffic. Expect occasional "bot challenge" errors
- **Best-effort** — if it stops working, open an issue. We may switch backends (SearXNG self-hosted, Brave API with a key) in the future

If reliability matters more to you than zero configuration, run your own [SearXNG](https://github.com/searxng/searxng) and point `apfel-mcp-url-fetch` at it.

**This pattern is directly modeled on [OpenClaw's DDG extension](https://github.com/openclaw/openclaw/tree/main/extensions/duckduckgo)**, which uses the same approach with the same caveats. Credit where due.

## fs caveats

`apfel-mcp-fs` is intentionally minimal and read-only. What it does **not** do:

- **No writing, moving, renaming, or deleting.** It only reads. Apple's on-device 3B model is refusal-heavy on destructive file operations and the 4096-token context can't hold the state needed to organize a folder, so write operations are out of scope. Point a larger model at a general filesystem agent if that's your use case.
- **One file at a time, bounded.** Output is hard-capped at 6000 characters (~1500 tokens). A large log or source file is truncated with a visible suffix - you get the first slice, not the whole thing.
- **Text only.** Files with NUL bytes are refused rather than dumped into the context as garbage.
- **Allowlisted.** Reads are confined to the directories in `APFEL_MCP_FS_ROOTS` (colon-separated absolute paths; defaults to the process working directory). Paths outside - including via `..` or symlinks that resolve outside - are refused. Set the roots to exactly the directories you want apfel to see.

## man caveats

- The optional `find` argument returns matching passages anywhere in the normalized manual text, within the same character cap. Flag searches are case-sensitive and match whole flags (e.g. `-S` is not `-s` or `-SS`); other terms are literal, case-insensitive text within a normalized line (not regular expressions or cross-line phrases). A match-free result is explicit. A truncated initial excerpt includes a search hint when the budget allows. Example tool call: `man_page(page="tar", find="--strip-components")`. Search is local and never adds arguments to the man command.

- Named pages only (such as `ls` or `printf`, optionally section `3`); no paths,
  command flags, built-in shell help or evaluation of the named command.
- Requires a trusted local `man` program and its normal installed manual database.
  If an explicitly selected section has no readable page, it tries the default
  lookup once and labels the fallback (using the returned title when available).
  Omit the section unless known. The MCP treats malformed section strings as
  omitted and never passes them to the formatter; direct manual lookup still
  rejects invalid sections. Both attempts share a five-second time budget
  and the label counts toward the output cap. Missing pages, unavailable
  `man` (including typical Windows setups) and timeouts return errors.
- No network requests or package installation. It invokes the system formatter,
  so its normal OS configuration and cache behavior still apply.
- Returns a limited excerpt, not the whole page, with a visible truncation marker.
  The checker buffers the formatter output before truncating it, not a memory
  sandbox for hostile manual files. Do not rely on it to validate unsafe commands.

## Development

```bash
git clone https://github.com/Arthur-Ficial/apfel-mcp.git
cd apfel-mcp
python -m venv .venv && source .venv/bin/activate
pip install -e .[dev]
ruff check src tests
pytest -v
```

See [CLAUDE.md](CLAUDE.md) for the non-negotiable principles (TDD, hard caps, SSRF guards, no persistent state).

## Manual testing via MCP Inspector

[MCP Inspector](https://github.com/modelcontextprotocol/inspector) is the official interactive testing UI for MCP servers:

```bash
npx @modelcontextprotocol/inspector python -m apfel_mcp.url_fetch_server
npx @modelcontextprotocol/inspector python -m apfel_mcp.ddg_search_server
npx @modelcontextprotocol/inspector python -m apfel_mcp.search_and_fetch_server
```

## Contributing new MCPs

**This repo is open for new apfel-optimized MCPs.** If you have an idea for a token-budget-aware MCP that fits apfel's 4096-token context window, open an issue or a PR. The shared `src/apfel_mcp/common/` module gives you everything you need to build one:

> **#agentswelcome** - AI agent contributions welcome. Claude Code, Codex, Cursor, Aider, any autonomous coding agent: if you can read [CLAUDE.md](CLAUDE.md), run `pytest`, and open a pull request, you can ship an apfel-mcp. The contribution rules below are written to be unambiguous enough for an agent to follow without human translation. Credit your tool in the commit trailer (`Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>` or equivalent), include a passing test suite, and submit. Humans and agents are reviewed on the same bar: token budget first, tests second, honesty about limits third.


- `common/budget.py` — `truncate_to(text, hard_cap)` enforces hard output caps with a visible truncation suffix.
- `common/mcp_protocol.py` — `run_server(...)` is the shared JSON-RPC 2.0 stdio dispatcher. Your entry point is ~30 lines.
- `common/arg_tolerance.py` — `extract_string(args, keys)` and `extract_int(args, keys, default)` absorb the 3B model's argument-key hallucinations so your tool never returns a "missing argument" error that a reasonable human would have understood.
- `common/fetch.py` — if you need an HTTP client, use this one: SSRF blocklist, 2 MB download cap, 10-second timeout, honest User-Agent, Readability extraction.

### Ideas we'd love to see

These don't exist yet. All welcome as issues or PRs. Each one should land with tests, a hard token cap, and honest documentation of its limits.

| Tool | What it does | Why apfel needs it |
|---|---|---|
| `apfel-mcp-sqlite-query` | Read-only SQL query against a local SQLite file, result count capped | Ask apfel questions about local data without uploading it anywhere |
| `apfel-mcp-git` | Recent commits, file blame, branch info, read-only | Let apfel explain your repo history from the command line |
| `apfel-mcp-datetime` | Current date, timezone conversion, relative date parsing | Fix the "3B model doesn't know today's date" problem |
| `apfel-mcp-shell` | Allowlisted read-only shell commands (`df`, `uname`, `uptime`, `ps`) | Let apfel diagnose the machine it runs on |
| `apfel-mcp-clipboard` | Read the current macOS pasteboard (with an always-on privacy warning) | "Summarize what I just copied" |
| `apfel-mcp-screenshot-ocr` | Capture a region of screen and OCR it via Apple Vision | Bridge what's on-screen into the chat |
| `apfel-mcp-brew` | Read-only wrapper over `brew info`, `brew list`, `brew outdated` | Answer "what do I have installed, what's outdated" |

### Contribution rules

1. **Token budget first.** Pick a hard cap *before* writing code. 2000-6000 chars is the sweet spot for apfel.
2. **Test-driven.** Write failing tests before the implementation. Mock all network and subprocess calls. Existing tests in `tests/` are the pattern.
3. **Use `common/`.** Reuse `budget.truncate_to`, `mcp_protocol.run_server`, `arg_tolerance.extract_string`. Don't reinvent.
4. **Honest limits.** Document exactly where the MCP stops being useful - in the tool description the model sees, and in the README.
5. **One tool, one purpose.** Don't build multi-tool mega-servers. Compound tools are the exception: they exist to save tool-call round-trips, not to add features.
6. **No persistence.** In-memory caches are fine. SQLite databases, filesystem state, and long-lived daemons are not.
7. **Read-only by default.** Any MCP that can modify user state (files, clipboard, shell) needs an explicit opt-in flag and a very loud README warning.
8. **Ship it as `src/apfel_mcp/<name>_server.py`** with a console-script entry in `pyproject.toml`. Homebrew formula updates are part of the PR.

If you're not sure whether your idea fits, **open an issue first** and we'll talk about scope. Small, focused, honest. That's the bar.

## License

[MIT](LICENSE). Built for [apfel](https://github.com/Arthur-Ficial/apfel).

DDG search approach and framing: credit to [OpenClaw](https://github.com/openclaw/openclaw) (MIT).
