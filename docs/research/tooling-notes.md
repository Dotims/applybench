# Tooling landscape notes (browser-agent benchmark harness)

All pages below were opened on **2026-12-23** (dates printed on a page are given next to the claim).
Method: official docs / pricing pages / GitHub READMEs and source / PyPI and npm registry JSON, fetched
without credentials. Every claim was read from the linked page on that date. Items that could not be opened or confirmed are marked
**UNVERIFIED** and collected again in section 9. Lines marked *Inference* are a reading of the source, where no direct quote exists.

---

## 1. Vendor computer-use / browser-use offerings

### 1.1 Anthropic

Sources (no date printed on the pages):
- Computer use tool: https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool
- Browser use tool: https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool
- SDK toolsets: https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk
- Pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Models: https://platform.claude.com/docs/en/about-claude/models/overview

**Computer use (desktop, screenshots + mouse/keyboard)**
- Current form: `{"type": "computer_toolset_20260801"}` in `tools`. **No beta header.** It is a *client
  toolset*: one declaration expands into 17 member tools: `screenshot`, `zoom`, `left_click`,
  `right_click`, `middle_click`, `double_click`, `triple_click`, `left_click_drag`, `mouse_move`,
  `left_mouse_down`, `left_mouse_up`, `cursor_position`, `scroll`, `type`, `key`, `hold_key`, `wait`.
- Calls arrive as `tool_use` blocks whose `name` is the member and which carry `"toolset_name": "computer"`;
  the `tool_result` must echo `toolset_name`. Several actions can arrive in one turn; they run in order,
  stop at the first failure, and the remaining ones must be answered with `is_error: true` and the exact
  text `Not executed: an earlier computer action in this turn failed.`
- Coordinates are screenshot pixels; the tool takes no display dimensions and the API does not downscale
  (image limits: 2,576 px long edge / 4,784 visual tokens on Opus 4.7 and later; earlier models 1,568 px /
  about 1.15 MP). `configs` enables/disables members; `disable_parallel_tool_use` forces one action per turn.
- Supported models (page front matter): `claude-fable-5-2`, `claude-mythos-5-2`, `claude-fable-5-1`,
  `claude-mythos-5-1`, `claude-fable-5`, `claude-mythos-5`, `claude-opus-5-6`, `claude-opus-5-5`,
  `claude-opus-5`, `claude-sonnet-5-6`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-haiku-5-5`,
  `claude-haiku-4-5-20251001`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, `claude-sonnet-4-6`,
  `claude-opus-4-5-20251101`.
- Earlier versions (still beta): `computer_20251124` with header `computer-use-2025-11-24`;
  `computer_20250124` with header `computer-use-2025-01-24`. Some models (for example Opus 5.5 / 5.6 on the
  Claude API) accept only the toolset form.
- Not available in Claude Managed Agents.
- Pricing (pricing page, "Computer use tool"): no surcharge, tokens only. Declaring
  `computer_toolset_20260801` with default members adds **about 4,500 input tokens** per request (about 4,590
  on Sonnet 5, about 4,520 on the others; disabling `zoom` removes about 410). Earlier versions: 466-499
  system-prompt tokens plus about 735 tokens per tool definition. Screenshots are billed as image input.

**Browser use (browser-specific tool, status "stable")**
- `{"type": "browser_toolset_20260801"}`, **no beta header**, `toolset_name: "browser"`. Client-side: your
  application executes every call (Playwright, CDP, ...); Anthropic does not run the browser.
- 27 default members: `navigate`, `screenshot`, `zoom`; `left_click`, `right_click`, `middle_click`,
  `double_click`, `triple_click`, `hover`, `left_click_drag`, `left_mouse_down`, `left_mouse_up`,
  `mouse_move`, `scroll`, `scroll_to`; `type`, `key`, `hold_key`, `wait`; `read_page`, `find`,
  `get_page_text`; `form_input`; `new_tab`, `list_tabs`, `switch_tab`, `close_tab`.
  4 optional members, off by default: `file_upload`, `read_console`, `read_network`, `javascript_exec`.
- `read_page` returns an accessibility tree with `[ref_N]` tags (filter `interactive` / `all`, depth, ref).
  Targets are either `{"type": "ref", "ref": "ref_2"}` or `{"type": "coordinate", "x", "y"}` (viewport
  pixels), so one tool covers both DOM/a11y-driven and vision-driven control. Tab state is passed in a
  `browser_state` content block. Halt text for skipped calls: `Not executed: an earlier action in this turn failed.`
- Supported models: `claude-fable-5-2`, `claude-mythos-5-2`, `claude-fable-5-1`, `claude-mythos-5-1`,
  `claude-fable-5`, `claude-mythos-5`, `claude-opus-5-6`, `claude-opus-5-5`, `claude-opus-5`,
  `claude-sonnet-5-6`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-haiku-5-5`, `claude-opus-4-8`
  (not Haiku 4.5, Opus 4.7/4.6/4.5, Sonnet 4.6).
- Pricing (pricing page, "Browser use tool"): tokens only. Default members add **about 6,600 input tokens**
  per request (about 6,670 on Sonnet 5, about 6,610 on the others); all four optional members add about 880.

**SDK helpers (status "beta")**
- Python/TypeScript SDK toolset classes: subclass `BetaAbstractBrowserToolset20260801` /
  `BetaAsyncAbstractBrowserToolset20260801` (or `BetaAbstractComputerToolset20260801`) to supply the driver,
  then run `client.beta.messages.tool_runner(model=..., tools=[browser], ...)`. Imports shown:
  `from anthropic.tools.browser import ...`, `from anthropic.tools.computer import ...`.
- Guides named by the page: https://github.com/anthropics/anthropic-sdk-python/blob/main/browser-toolset.md ,
  `computer-toolset.md` in the same repo, example CDP driver at
  https://github.com/anthropics/claude-quickstarts/tree/main/browser-toolset . Partner drivers listed:
  Browser Use, Browserbase (Stagehand), Daytona, E2B. (Linked guides themselves not opened: UNVERIFIED.)
- `anthropic` on PyPI: 2.25.0, uploaded 2026-12-22 (https://pypi.org/project/anthropic/).

### 1.2 OpenAI

Sources:
- Guide: https://developers.openai.com/api/docs/guides/tools-computer-use
- Models: https://developers.openai.com/api/docs/models and per-model pages
  `https://developers.openai.com/api/docs/models/<id>`
- Deprecations: https://developers.openai.com/api/docs/deprecations
- Pricing: https://developers.openai.com/api/docs/pricing
- Agents SDK tools doc: https://raw.githubusercontent.com/openai/openai-agents-python/main/docs/tools.md

Facts:
- Responses API tool: `tools: [{"type": "computer"}]` (GA; no display size or environment argument).
- The model returns a `computer_call` item with `call_id`, an ordered `actions[]` batch,
  `pending_safety_checks`, `status`. Action types: `click` (button left/right/wheel/back/forward, x, y,
  optional keys), `double_click`, `drag` (path), `move`, `scroll` (x, y, scroll_x, scroll_y), `keypress`
  (keys), `type` (text), `wait`, `screenshot`.
- You answer with `computer_call_output` containing
  `{"type": "computer_screenshot", "image_url": "data:image/png;base64,...", "detail": "original"}` and
  continue with `previous_response_id`.
- `computer_use` appears under "Supported tools" on the model pages of `gpt-6.3-astra`, `gpt-6.2-sol`,
  `gpt-6.1-terra` (described as the model for "precise computer use"), `gpt-6-luna`, `gpt-6-astra`,
  `gpt-5.4-mini`.
- The old `computer-use-preview` model (tool `computer_use_preview` with `environment`, `display_width`,
  `display_height`) was shut down on **Jul 23, 2026** (announced Apr 22, 2026; listed replacement
  `gpt-5.6-terra`) per the deprecations page.
- The guide recommends, for GPT-6 Astra, a **code-execution harness** (a function tool such as `exec_js`
  that runs Playwright code) and says "The `computer` tool remains supported as an alternative".
- SDK helpers named in the guide: `ComputerToolset` / `AsyncComputerToolset` (`from openai import
  AsyncComputerToolset`), `BrowserToolset` / `AsyncBrowserToolset` (`from openai.lib.browser import
  AsyncBrowserToolset`, with `members=["read_page", "type", "click"]`; the driver's operations are exposed
  as function tools), `AsyncResponsesToolRunner` (`openai.lib.responses_tool_runner`). The guide pins
  `openai==3.31.0 playwright==1.61.0`, Python 3.11+.
- Agents SDK (`openai-agents` 0.29.0, 2026-12-21, MIT, https://pypi.org/project/openai-agents/):
  `ComputerTool(computer=...)` with a `Computer` / `AsyncComputer` implementation (`screenshot`, `click`,
  `double_click`, `scroll`, `type`, `wait`, `move`, `keypress`, `drag`) and an `on_safety_check` callback;
  the example uses `gpt-6.1-terra`.
- Pricing: no computer-use line item. Pricing page: "Tokens used for built-in tools are billed at the chosen
  model's per-token rates"; guide: "Screenshots count as image input".
- `openai` on PyPI: 3.76.1, uploaded 2026-12-23.
- Not read: the separate "computer use integration" guide (192 KB) and the Agents API hosted-browser guide:
  UNVERIFIED.

### 1.3 Google (Gemini)

Sources: https://ai.google.dev/gemini-api/docs/computer-use , https://ai.google.dev/gemini-api/docs/models ,
https://ai.google.dev/gemini-api/docs/pricing

- Tool: `{"type": "computer_use", "environment": "browser"}` (also `mobile`, `desktop`; optional
  `"enable_prompt_injection_detection": True`), called through the **Interactions API**:
  `client.interactions.create(model="gemini-helium", input=..., tools=[...])`. Needs `google-genai`
  >= 2.7.0 (PyPI latest 3.12.0, 2026-12-18).
- The model returns `function_call` steps with an `intent` field; coordinates are **normalized 0-999** and
  the client converts them to pixels; the screenshot goes back in a `function_result`; a `safety_decision`
  may require user confirmation.
- Browser actions: `click`, `double_click`, `triple_click`, `middle_click`, `right_click`, `mouse_down`,
  `mouse_up`, `move`, `type` (text, press_enter), `drag_and_drop`, `wait`, `press_key`, `key_down`,
  `key_up`, `hotkey`, `take_screenshot`, `scroll` (direction, magnitude_in_pixels), `go_back`,
  `navigate` (url), `go_forward`.
- Supported models: `gemini-4-carbon`, `gemini-4-neon`, `gemini-helium`, `gemini-4-hydrogen`,
  `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3-flash-preview`. The dedicated
  `gemini-2.5-computer-use-preview-10-2025` is shut down.
- Pricing (pricing page): free tier "Not available"; paid "Charged as regular tokens per model pricing".
- Reference implementation named by the docs: https://github.com/google/computer-use-preview (not opened).

*Inference:* three different wire shapes (Anthropic toolset members, OpenAI `computer_call.actions[]`,
Gemini `function_call` with 0-999 coordinates). An adapter interface needs a normalised action type plus a
per-vendor coordinate transform, and must support batches of actions per model turn.

---

## 2. API prices (USD per 1M tokens)

### 2.1 Anthropic  -  https://platform.claude.com/docs/en/about-claude/pricing (no date on page)

| Model | API id | Input | 5m cache write | 1h cache write | Cache hit | Output |
|---|---|---|---|---|---|---|
| Claude Fable 5.2 | `claude-fable-5-2` | 8 | 10 | 16 | 0.20 | 40 |
| Claude Fable 5.1 | `claude-fable-5-1` | 10 | 12.50 | 20 | 0.25 | 50 |
| Claude Fable 5 | `claude-fable-5` | 10 | 12.50 | 20 | 1 | 50 |
| Claude Opus 5.6 | `claude-opus-5-6` | 4 | 5 | 8 | 0.20 | 20 |
| Claude Opus 5.5 | `claude-opus-5-5` | 4 | 5 | 8 | 0.20 | 20 |
| Claude Opus 5 / 4.8 / 4.7 / 4.6 / 4.5 | `claude-opus-5`, `claude-opus-4-8`, ... | 5 | 6.25 | 10 | 0.50 | 25 |
| Claude Sonnet 5.6 | `claude-sonnet-5-6` | 2 | 2.50 | 4 | 0.10 | 10 |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | 2 | 2.50 | 4 | 0.10 | 10 |
| Claude Sonnet 5 | `claude-sonnet-5` | 2 | 2.50 | 4 | 0.20 | 10 |
| Claude Sonnet 4.6 | `claude-sonnet-4-6` | 3 | 3.75 | 6 | 0.30 | 15 |
| Claude Haiku 5.5, prompt <= 100,000 tokens | `claude-haiku-5-5` | 0.10 | 0.125 | 0.20 | 0.01 | 0.50 |
| Claude Haiku 5.5, prompt > 100,000 tokens | `claude-haiku-5-5` | 0.50 | 0.625 | 1 | 0.05 | 2.50 |
| Claude Haiku 4.5 | `claude-haiku-4-5-20251001` | 1 | 1.25 | 2 | 0.10 | 5 |

- Model ids from https://platform.claude.com/docs/en/about-claude/models/overview . Current line-up:
  `claude-fable-5-2` (most capable), `claude-opus-5-6` (recommended default), `claude-sonnet-5-6`,
  `claude-haiku-5-5`; all 1M context, 128K max output. (Mythos 5.x is priced like the matching Fable and has
  limited availability.)
- Cache-hit multiplier: 0.025x (Fable/Mythos 5.2 and 5.1), 0.05x (Opus 5.6/5.5, Sonnet 5.6/5.5), 0.1x all
  others. Cache writes 1.25x (5 min) and 2x (1 h).
- Haiku 5.5 is **priced by prompt length per request**: the prompt length counts all input tokens including
  cache reads and writes; above 100,000 the whole request uses the higher prices.
- Other 4.6+ models: full 1M context at standard price. Batch API: 50% off. `inference_geo: "us"`: 1.1x.
- Tokenizer note: Claude 4.7 and later produce about 30% more tokens for the same text than Sonnet 4.6 and
  earlier.
- Tool-use system prompt tokens (tool_choice auto/none; any/tool in brackets): Opus 5.6 285; Opus 5.5 286;
  Opus 5 286 (406); Opus 4.8 290 (410); Sonnet 5.6 285; Sonnet 5.5 286; Sonnet 5 354 (474); Haiku 5.5 286
  (406); Haiku 4.5 496 (588).
- No free tier; minimum credit purchase $5.

### 2.2 OpenAI  -  https://developers.openai.com/api/docs/pricing (Standard tier; no date on page)

"Short" = requests with up to 272,000 input tokens (including cached input). Above that, "Long" rates
apply to **all** input and output tokens of the request.

| Model id | Input | Cached input | Output | Cache write 30m | Cache write 12h | Long: input / cached / output |
|---|---|---|---|---|---|---|
| `gpt-6.3-astra` (flagship) | 8.00 | 0.40 | 40.00 | 10.00 | 20.00 | 16.00 / 0.80 / 60.00 |
| `gpt-6.2-sol` (everyday) | 2.00 | 0.10 | 10.00 | 2.50 | 5.00 | 4.00 / 0.20 / 15.00 |
| `gpt-6.1-terra` (fast) | 1.00 | 0.05 | 5.00 | 1.25 | 2.50 | 2.00 / 0.10 / 7.50 |
| `gpt-6-luna` (most efficient) | 0.10 | 0.01 | 0.50 | 0.125 | 0.25 | 0.20 / 0.02 / 0.75 |
| `gpt-6.2-astra` | 8.00 | 0.40 | 40.00 | 10.00 | 20.00 | 16.00 / 0.80 / 60.00 |
| `gpt-6-astra` | 10.00 | 1.00 | 50.00 | 12.50 | 25.00 | 20.00 / 2.00 / 75.00 |
| `gpt-6.1-sol` | 2.00 | 0.10 | 10.00 | 2.50 | 5.00 | 4.00 / 0.20 / 15.00 |
| `gpt-6-sol` | 2.00 | 0.20 | 10.00 | 2.50 | 5.00 | 4.00 / 0.40 / 15.00 |
| `gpt-5.6-sol` | 5.00 | 0.50 | 30.00 | 6.25 | 12.50 | 10.00 / 1.00 / 45.00 |
| `gpt-5.6-terra` | 2.00 | 0.20 | 12.00 | 2.50 | 5.00 | 4.00 / 0.40 / 18.00 |
| `gpt-5.6-luna` | 0.20 | 0.02 | 1.20 | 0.25 | 0.50 | 0.40 / 0.04 / 1.80 |
| `gpt-5.5` | 5.00 | 0.50 | 30.00 | - | - | 10.00 / 1.00 / 45.00 |
| `gpt-5.4` | 2.50 | 0.25 | 15.00 | - | - | 5.00 / 0.50 / 22.50 |
| `gpt-5.4-mini` | 0.75 | 0.075 | 4.50 | not listed | not listed | not listed |
| `gpt-5.4-nano` | 0.20 | 0.02 | 1.25 | not listed | not listed | not listed |

(`gpt-5.4-mini` and `gpt-5.4-nano` sit in a second table that has only Input / Output / Cached input columns.)

- Models overview (https://developers.openai.com/api/docs/models): 1.05M context, 128K max output for the
  GPT-6 line.
- Batch and Flex are 50% lower; Fast mode is 2x ("Priority processing was renamed Fast mode on July 30,
  2026"); regional processing +10%.
- Built-in tools table lists web search ($10 / 1k calls), containers and file search; nothing for computer use.
- https://openai.com/api/ shows matching input/output prices for the four current models.
  https://openai.com/api/pricing/ redirects to plan pricing (no token prices).

### 2.3 Google  -  https://ai.google.dev/gemini-api/docs/pricing (Standard paid tier; no "last updated" on page)

| Model id | Input | Output (incl. thinking) | Context caching | Free tier |
|---|---|---|---|---|
| `gemini-4-carbon` (strongest) | 4.00 | 20.00 | 0.20 | no |
| `gemini-4-neon` | 3.00 | 15.00 | 0.15 | no |
| `gemini-helium` | 1.50 | 7.50 | 0.075 | yes |
| `gemini-4-hydrogen` | 1.50 | 7.50 | 0.075 | yes |
| `gemini-3.8-flash` | 0.75 through December 31, 2026; 1.50 starting January 1, 2027 | 3.75; then 7.50 | 0.075; then 0.15 | yes |
| `gemini-3.5-flash-lite` | 0.30 (text/image/video/audio) | 2.50 | 0.03 | yes |
| `gemini-3.1-flash-lite` | 0.25 (text/image/video), 0.50 (audio) | 1.50 | 0.025 (0.05 audio) | yes |

- Carbon, Neon, Helium, Hydrogen: "Implicit caching only (explicit caching is not supported)".
- 3.8 Flash and the Flash-Lite models also list a cache storage price ($0.50 per 1M tokens per hour through
  December 31, 2026 for 3.8 Flash; $1.00 for 3.5 Flash-Lite).
- "Every token the model processes is counted and billed, including thinking tokens and internal tool
  system instructions and function declarations when using grounding."
- Batch: 50% off. `gemini-4-argon` is deprecated and routes to Carbon from Dec 15, 2026 (models page).
- **A price change lands on 2027-01-01 for `gemini-3.8-flash`**; a price table needs effective dates.

### 2.4 Open-weight models on Together AI

Sources: https://docs.together.ai/docs/serverless-models (model strings + prices) and
https://www.together.ai/pricing (prices match). No date on the pages.

| API model string | Input | Cached input | Output | Context | Function calling / structured output |
|---|---|---|---|---|---|
| `deepseek-ai/DeepSeek-V4.1-Flash` | 0.30 | 0.006 | 1.20 | 1,000,000 | Yes / Yes |
| `moonshotai/Kimi-K3.1-Pro` | 2.00 | 0.20 | 10.00 | 1,048,576 | Yes / Yes |
| `zai-org/GLM-5.3` | 1.26 | 0.234 | 3.96 | 1,048,575 | Yes / Yes |
| `zai-org/GLM-5.3-Flash` | 0.15 | 0.03 | 0.50 | 1,048,575 | Yes / Yes |
| `Qwen/Qwen3.5-9B` | 0.17 | - | 0.25 | 262,144 | Yes / Yes |
| `MiniMaxAI/MiniMax-M3.1-Flash` | 0.15 | 0.015 | 0.60 | 1,048,576 | Yes / Yes |
| `thinkingmachines/Inkling-2-Small` | 0.30 | 0.03 | 1.00 | 1,048,576 | Yes / Yes |

- Dated/variant ids exist with different prices (for example `deepseek-ai/DeepSeek-V4.1-Flash-1017-fast`
  0.60 / 0.012 / 2.40, `...-1214` 0.24 / 0.0048 / 0.96); US-only inference is priced higher (for example
  GLM-5.3 US-only 1.575 / 0.2925 / 4.95).
- `Qwen/Qwen3.5-9B` is the same family as the local `qwen3.5:9b` in section 8, which allows a
  hosted-vs-local comparison of one model.
- UNVERIFIED: the licence of each hosted model's weights was not checked individually.

*Inference for the price table:* the schema needs, per model: input, cached-input, output, cache-write
(one or two TTLs), a prompt-length threshold with a second price set (OpenAI 272K, Haiku 5.5 100K), and an
effective-date range (Gemini 3.8 Flash). Vendor tool definitions add fixed input tokens (Anthropic 4.5K-6.6K
per request) which show up in normal usage counts.

---

## 3. Open browser-agent frameworks

### 3.1 browser-use

Sources: https://github.com/browser-use/browser-use (README),
https://github.com/browser-use/browser-use/blob/main/MIGRATING.md , https://pypi.org/project/browser-use/ ,
https://browser-use.com/pricing , https://docs.browser-use.com/llms.txt

- Version **1.0.12**, PyPI upload and GitHub release 2026-12-08. MIT. Python >=3.11,<4.0. 124,148 stars
  (GitHub API, 2026-12-23), last push 2026-12-21. README: "Pin the exact version (`==`, never `>=`)".
- 1.0 is a different design from 0.x: "The agent writes Python against raw CDP in a persistent REPL, on
  Pydantic AI", with browser-harness helpers. No Playwright page objects. `mode='ultrafast'` "acts on
  accessibility-tree ids". Screenshots are used unless `use_vision=False`.
- **Defaults are cloud:** `Browser()` is a Browser Use Cloud browser and the default model is `bu-4.0` on the
  Browser Use gateway (needs `BROWSER_USE_API_KEY`). Fully local form from the README:
  `Agent(task, llm=ChatOpenAI('gpt-6-luna'), browser=Browser('chromium'))`.
- Ollama: README FAQ says to use `ChatOpenAI(model, base_url='http://localhost:11434/v1', api_key='ollama')`
  with `Browser('chromium')`. Other models: `ChatAnthropic`, `ChatGoogle`, or any Pydantic AI model string.
- Attach: `Browser('chrome')` attaches to the Chrome you have open (remote debugging enabled);
  `cdp_url` is "kept" in 1.0 (`Browser(cdp_url=...)`, MIGRATING.md). The 0.x arguments `page`,
  `browser_context`, `context` are removed, so **an existing Playwright `Page` cannot be handed over**; a
  CDP endpoint can.
- Observability (MIGRATING.md): Pydantic AI "emits OpenTelemetry spans for every model request and tool call
  (`invoke_agent`, `chat <model>`, `execute_tool python`) once instrumentation is on:
  `pydantic_ai.Agent.instrument_all()`".
- MCP: `browser-use --mcp` serves one tool, `browser_exec`.
- Telemetry is on by default; `ANONYMIZED_TELEMETRY=false` turns it off.
- Hosted pricing (https://browser-use.com/pricing): pay as you go; browsers $0.06 per hour; home-IP proxy
  $5 / GB (proxy off $0.20 / GB); $1 free credit with Google/GitHub/Microsoft/Apple sign-up; models per 1M
  tokens input / cached / output: BU 4.0 Mini $0.20 / $0.02 / $1.00, BU 4.0 Default $1.80 / $0.09 / $9.00,
  BU 4.0 Pro $3.00 / $0.15 / $15.00; bring your own key = provider cost + 20%.
- Could not load on the second attempt (Vercel checkpoint, HTTP 403):
  https://docs.browser-use.com/open-source/browsers.md and `/open-source/observability.md`. The claims above
  rest on the README and MIGRATING.md in the repository.

### 3.2 Stagehand (Browserbase)

Sources: https://github.com/browserbase/stagehand , https://www.npmjs.com/package/@browserbasehq/stagehand ,
https://pypi.org/project/stagehand/ , https://docs.stagehand.dev/v4/migrations/playwright ,
https://docs.stagehand.dev/v4/configuration/browser , https://docs.stagehand.dev/v4/configuration/models ,
https://www.browserbase.com/pricing

- `@browserbasehq/stagehand` **4.5.0** (npm 2026-11-25; latest GitHub release 2026-12-16); Python package
  `stagehand` 4.5.0 (PyPI 2026-11-25, Python >=3.11); a 3.x line continues (3.7.5, 2026-12-11). MIT.
  TypeScript, Python, Go. 26,392 stars. Node >=22.18.0.
- Primitives `act`, `observe`, `extract`. Works on accessibility-tree snapshots merged across frames, with
  XPath selectors; screenshots optional.
- v4 docs: "Stagehand v4 drives Chromium over the Chrome DevTools Protocol and has no Playwright dependency,
  so you can't hand a Playwright `Page` to `act()`. There is no interop".
- Attach to an existing browser: `await local_browser.connect(cdp_url="http://127.0.0.1:9222")` (Python),
  `localBrowser.connect({ cdpUrl: ... })` (TypeScript); it loads a Stagehand browser extension into that
  browser. Local launch: `local_browser.launch(headless=True)`.
- Models: five first-class providers with `provider/model` names. "There is no base URL option ...
  self-hosted models, and any other custom endpoint go through the bring-your-own-LLM callback" (a
  `generate` function you write). **Ollama is not named** in the v4 models page; it would go through that
  callback.
- Hosted (Browserbase): Free $0 (1 browser hour, $5 model tokens); Developer $20/mo (100 browser hours, then
  $0.12 per browser hour); Startup $99/mo (500 hours, then $0.10 per hour); Scale custom. Hosted MCP server
  at https://mcp.browserbase.com/mcp (navigate, act, observe, extract).

### 3.3 Skyvern

Sources: https://github.com/Skyvern-AI/skyvern , https://pypi.org/project/skyvern/ ,
https://www.skyvern.com/docs/sdk-reference/browser-automation/browsers , https://www.skyvern.com/pricing

- **v1.0.59** (2026-12-19). **AGPL-3.0**. Python 3.11-3.13 per README (PyPI `requires_python`
  >=3.11.5,<3.15) plus a TypeScript client. 23,742 stars.
- README: "automates browser-based workflows using LLMs and computer vision"; "Skyvern is a Playwright
  extension that adds AI-powered browser automation" (standard Playwright actions take an optional `prompt`).
- Ollama: listed in the README's supported-LLM table ("Run any locally hosted model via Ollama").
- Library use: `Skyvern.local()` (`pip install "skyvern[local]"`), `page.agent.run_task(prompt)`,
  `await skyvern.connect_to_browser_over_cdp(cdp_url="http://localhost:9222")`,
  `await skyvern.launch_local_browser(...)`, or `browser_address="http://127.0.0.1:9222"`.
- Telemetry on by default (`SKYVERN_TELEMETRY=false`).
- Hosted: Hobby $29/month (30,000 credits), Pro $149/month (150,000 credits), Enterprise custom; 14-day
  trial. "One credit is $0.001"; an action costs 30 credits, a cached-code action 15, browser uptime 200
  credits per hour.

### 3.4 One more that is clearly prominent: agent-browser (Vercel Labs)

Sources: https://github.com/vercel-labs/agent-browser (README), https://www.npmjs.com/package/agent-browser

- `agent-browser` **0.45.1** (npm 2026-12-15), Apache-2.0, Node >=22, 56,716 stars (page JSON, 2026-12-23).
- "a native Rust CLI that gives an AI agent a browser it can drive one command at a time. `snapshot` returns
  the page as compact text with a ref such as `@e1` for each element." Daemon controls the browser over CDP;
  attach to a running Chrome with `--cdp` or `--auto-connect`; `agent-browser mcp` starts an MCP server over
  stdio. It is a tool for agents, not an agent loop, so "Ollama support" does not apply.
- Checked and not prominent enough to include: `notte` (PyPI 1.10.45, 2026-12-21, **SSPL-1.0**, 2,146 stars),
  `magnitude-core` (npm 0.3.1, last release 2026-02-08, 4,174 stars). Star counts seen on other repository
  pages the same day, for scale: `browser-use/browser-harness` 19,569, `microsoft/playwright-cli` 16,161,
  `nanobrowser/nanobrowser` 14,645, `microsoft/magentic-ui` 10,143, `steel-dev/steel-browser` 8,137,
  `hyperbrowserai/HyperAgent` 1,646 (only the star count was read for these six; nothing else is claimed).

| | browser-use 1.0.12 | Stagehand 4.5.0 | Skyvern 1.0.59 |
|---|---|---|---|
| Licence | MIT | MIT | AGPL-3.0 |
| Language | Python | TS / Python / Go | Python (+ TS client) |
| Control | model writes Python against raw CDP; a11y ids in ultrafast mode; screenshots by default | a11y-tree snapshot + XPath over CDP | Playwright + vision LLMs |
| Ollama | yes, via OpenAI-compatible `base_url` | only through a custom `generate` callback | yes (listed) |
| Existing Playwright page | no | no | yes (Playwright extension) |
| Existing CDP endpoint | yes (`cdp_url`) | yes (`connect(cdp_url=...)`) | yes (`connect_to_browser_over_cdp`) |

---

## 4. Playwright MCP  -  https://github.com/microsoft/playwright-mcp (README)

- `@playwright/mcp` **0.0.88**, npm and GitHub release 2026-12-17. Apache-2.0. Node 20 or newer. Binary
  `playwright-mcp`. 41,353 stars. Depends on a Playwright 1.67 alpha build (npm metadata).
- Launch: standard client config `{"command": "npx", "args": ["@playwright/mcp@latest"]}` (stdio).
  Standalone HTTP: `npx @playwright/mcp@latest --port 8931`, client `url` `http://localhost:8931/mcp`.
  Docker: `mcr.microsoft.com/playwright/mcp` ("only supports headless chromium"). Programmatic:
  `import { createConnection } from '@playwright/mcp'`.
- Headed by default; `--headless` to change. Profile: persistent by default, `--isolated` for an in-memory
  profile ("A persistent profile can only be used by one browser instance at a time").
- **Snapshot vs vision:** default is accessibility snapshots ("Uses Playwright's accessibility tree, not
  pixel-based input"; "No vision models needed"). Coordinate tools are opt-in with `--caps=vision`.
  `--caps <caps>` help text lists "vision, pdf, devtools"; the tool list also names capability groups
  `config`, `network`, `storage`, `testing`.
- **Attach to an existing browser:** `--cdp-endpoint <endpoint>` ("CDP endpoint to connect to. Also a URL
  such as remote-debugging://chrome, or extension://chrome/Default ..."), env
  `PLAYWRIGHT_MCP_CDP_ENDPOINT`; also `--cdp-header`, `--cdp-timeout` (default 30000 ms), and `--extension`
  (Edge/Chrome with the Playwright Extension).
- Other useful flags: `--image-responses allow|omit|only`, `--snapshot-mode full|none`, `--snapshot-boxes`,
  `--viewport-size 1280x720`, `--init-script`, `--storage-state`, `--test-id-attribute`,
  `--timeout-action` (5000 ms), `--timeout-navigation` (60000 ms), `--allowed-origins` / `--blocked-origins`
  ("does not serve as a security boundary"), `--no-webmcp`, `--secrets`.
- Tools, core automation (24): `browser_click`, `browser_close`, `browser_console_messages`, `browser_drag`,
  `browser_drop`, `browser_emulate_media`, `browser_evaluate`, `browser_file_upload`, `browser_fill_form`,
  `browser_find`, `browser_handle_dialog`, `browser_hover`, `browser_navigate`, `browser_navigate_back`,
  `browser_network_request`, `browser_network_requests`, `browser_press_key`, `browser_resize`,
  `browser_run_code_unsafe`, `browser_select_option`, `browser_snapshot`, `browser_take_screenshot`,
  `browser_type`, `browser_wait_for`.
- Tab management: `browser_tabs`.
- Opt-in groups: config `browser_get_config`; network `browser_network_state_set`, `browser_route`,
  `browser_route_list`, `browser_unroute`; storage `browser_cookie_clear|delete|get|list|set`,
  `browser_localstorage_clear|delete|get|list|set`, `browser_sessionstorage_clear|delete|get|list|set`,
  `browser_set_storage_state`, `browser_storage_state`; devtools `browser_annotate`, `browser_hide_highlight`,
  `browser_highlight`, `browser_resume`, `browser_start_recording`, `browser_start_tracing`,
  `browser_start_video`, `browser_stop_recording`, `browser_stop_tracing`, `browser_stop_video`,
  `browser_video_chapter`, `browser_video_hide_actions`, `browser_video_show_actions`; vision
  `browser_mouse_click_xy`, `browser_mouse_down`, `browser_mouse_drag_xy`, `browser_mouse_move_xy`,
  `browser_mouse_up`, `browser_mouse_wheel`; pdf `browser_pdf_save`; testing `browser_generate_locator`,
  `browser_verify_element_visible`, `browser_verify_list_visible`, `browser_verify_text_visible`,
  `browser_verify_value`.
- The README itself steers coding agents to the CLI (https://github.com/microsoft/playwright-cli,
  `@playwright/cli` 0.1.27) and keeps MCP for "specialized agentic loops".
- `playwright` on npm and PyPI: 1.66.1.

*Inference:* the benchmark's own MCP server can either wrap Playwright directly or let Playwright MCP attach
to the harness-owned browser through `--cdp-endpoint`; both the snapshot and the vision tool sets exist, so
an evaluated MCP client can be compared in both modes.

---

## 5. Model Context Protocol

Sources: https://modelcontextprotocol.io/specification/latest (redirects to `/specification/2026-07-28`),
https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning ,
https://modelcontextprotocol.io/specification/2026-07-28/changelog ,
`.../2026-07-28/basic/transports` , `.../2026-07-28/server/tools` ,
https://github.com/modelcontextprotocol/python-sdk (README), https://py.sdk.modelcontextprotocol.io/
(pages `fastmcp/`, `run/`, `servers/media/`, `advanced/low-level-server/`, `run/opentelemetry/`),
https://pypi.org/project/mcp/

- **Current spec revision: `2026-07-28`** ("The **current** protocol version is 2026-07-28"). Previous
  revision: `2025-11-25`.
- 2026-07-28 is a large change: the protocol is **stateless**. Removed: the `initialize` /
  `notifications/initialized` handshake, protocol-level sessions and the `Mcp-Session-Id` header, `ping`,
  `logging/setLevel`, SSE resumability. Every request carries protocol version and client capabilities in
  `_meta` (`io.modelcontextprotocol/protocolVersion`, `.../clientCapabilities`); servers MUST implement
  `server/discover`; results carry a required `resultType` (`"complete"` or `"input_required"`);
  server-initiated requests are replaced by Multi Round-Trip Requests; "Servers that need cross-call state
  use explicit, server-minted handles passed as ordinary tool arguments". Deprecated: Roots, Sampling,
  Logging, and the HTTP+SSE transport. The changelog also documents OpenTelemetry trace context propagation
  in `_meta` (`traceparent`, `tracestate`, `baggage`).
- Transports: **stdio** ("newline-delimited messages over the standard streams of a client-launched
  subprocess") and **Streamable HTTP** ("each message is an HTTP POST to a single MCP endpoint; replies
  arrive as a JSON object or a request-scoped SSE stream"). Custom transports are allowed.
- **Tools can return images:** tool result content types are text, image, audio, resource links and
  embedded resources, plus `structuredContent` (any JSON value matching `outputSchema`). Image block:
  `{"type": "image", "data": "<base64>", "mimeType": "image/png"}`.
- Official Python SDK: PyPI package **`mcp` 2.4.1** (upload 2026-12-23; GitHub release v2.4.1 2026-12-21).
  MIT. Python 3.11+. A 1.x line is still released (v1.30.1, 2026-12-21). "v2 supports the 2026-07-28
  protocol version" and earlier versions for legacy clients.
- **Recommended way to write a server:** the high-level class is now **`MCPServer`**
  (`from mcp.server import MCPServer`; decorators `@mcp.tool()`, `@mcp.resource(...)`, `@mcp.prompt()`),
  schemas derived from type hints. It was called `FastMCP` in v1: "On v2, the import fails with
  `No module named 'mcp.server.fastmcp'`". The low-level class is `Server`
  (`from mcp.server import Server, ServerRequestContext`), for hand-written schemas, full control of the
  result (`_meta`, `is_error`, `structured_content`) or custom methods: "For everything else, stay on
  `MCPServer`".
- **FastMCP is now a separate project:** `from fastmcp import FastMCP`, PyPI `fastmcp` 4.2.11 (2026-12-22),
  Apache-2.0, https://github.com/PrefectHQ/fastmcp , https://gofastmcp.com . It is not the official SDK.
- Running: `mcp.run()` defaults to stdio; `mcp.run(transport="streamable-http", port=3001)` serves
  `http://127.0.0.1:3001/mcp` (defaults host `127.0.0.1`, port `8000`, path `/mcp`; options
  `json_response`, `stateless_http`). `transport="sse"` still exists: "Don't build anything new on it".
  CLI extra: `pip install "mcp[cli]"` gives `mcp dev`, `mcp run`, `mcp install`.
- Returning a screenshot from Python: annotate the return type as `Image`
  (`from mcp.server.mcpserver import Image`; `Image(path=...)` or `Image(data=...)`); on the wire it becomes
  `ImageContent(type="image", data=<base64>, mime_type="image/png")`. `Audio` works the same way.
- Client: `from mcp import Client`; `Client("http://localhost:8000/mcp")` or a stdio subprocess; servers can
  be called in memory from pytest.
- Built-in tracing: every server emits an OpenTelemetry `SERVER` span per message (depends only on
  `opentelemetry-api`); a `tools/call` span is named `tools/call <tool>` and carries `mcp.method.name`,
  `mcp.protocol.version`, `jsonrpc.request.id`, `gen_ai.operation.name = "execute_tool"`,
  `gen_ai.tool.name`.
- TypeScript SDK `@modelcontextprotocol/sdk` 1.32.3 (npm).

---

## 6. OpenTelemetry GenAI semantic conventions

Sources: https://opentelemetry.io/docs/specs/semconv/gen-ai/ (now a "Moved" page),
https://github.com/open-telemetry/semantic-conventions-genai (README, `docs/README.md`,
`docs/gen-ai/client-inference.md`, `invoke-agent.md`, `client-invoke-agent.md`, `execute-tool.md`,
`docs/gen-ai/registry/spans/*.md`, `docs/mcp/README.md`, `CHANGELOG.md`),
https://raw.githubusercontent.com/open-telemetry/semantic-conventions/v1.41.0/docs/gen-ai/README.md ,
https://github.com/open-telemetry/opentelemetry-python-genai (README and package READMEs)

- **Status: Development** (every GenAI page, span, metric and attribute that was opened is marked Development; only
  shared attributes such as `error.type`, `server.address`, `server.port` are Stable).
- **The conventions moved** out of `open-telemetry/semantic-conventions` into
  **`open-telemetry/semantic-conventions-genai`**. First standalone release **v0.1.0**, published
  2026-11-21 (releases feed); it lists changes since semantic-conventions v1.41.0 and depends on v1.45.0.
  Schema URL form: `https://opentelemetry.io/schemas/semconv-genai-dev/X.Y.Z-dev`.
- **Model call**  -  span type `gen_ai.client.inference`. Name `{gen_ai.operation.name} {gen_ai.request.model}`
  (else `{gen_ai.operation.name}`). Kind `CLIENT`. Required: `gen_ai.operation.name`,
  `gen_ai.provider.name`. Conditionally required: `error.type`, `gen_ai.request.model` (if available),
  `gen_ai.conversation.id`, `gen_ai.output.type`, `gen_ai.request.stream`, ... Recommended:
  `gen_ai.response.model`, `gen_ai.response.id`, `gen_ai.response.finish_reasons`,
  `gen_ai.request.max_tokens`, `gen_ai.request.temperature`, `gen_ai.usage.input_tokens`,
  `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`,
  `gen_ai.usage.cache_write.input_tokens`, `gen_ai.usage.reasoning.output_tokens`, `server.address`.
  Opt-in content: `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`,
  `gen_ai.tool.definitions` (structured values, not JSON strings).
- Token semantics: `gen_ai.usage.input_tokens` "SHOULD include cached tokens and input tokens of all
  modalities"; the cache_read / cache_write values "SHOULD be included in `gen_ai.usage.input_tokens`";
  `gen_ai.usage.output_tokens` "SHOULD include reasoning tokens". Warning in the docs: "Don't sum
  `gen_ai.usage.*` over all spans without filtering by operation name", because agent and inference spans
  report the same tokens.
- **Agent invocation (in process)**  -  span type `gen_ai.invoke_agent.internal`. Name
  `{gen_ai.operation.name} {gen_ai.agent.name}`. Kind `INTERNAL`. `gen_ai.operation.name` =
  `invoke_agent` (LLM drives control flow), `invoke_workflow` (application-defined flow) or
  `invoke_{framework_entrypoint}` such as `invoke_runner`. Attributes: `gen_ai.agent.name`,
  `gen_ai.agent.description`, `gen_ai.agent.invocation.root`, `gen_ai.conversation.id`,
  `gen_ai.request.model`, `gen_ai.response.finish_reasons`, `gen_ai.usage.input_tokens` /
  `gen_ai.usage.output_tokens` (sum over the invocation's own inference calls, excluding sub-agents).
  v0.1.0 removed `gen_ai.agent.id`, `gen_ai.agent.version`, `gen_ai.provider.name` and the cache token
  attributes from this span. Remote agents use `gen_ai.client.invoke_agent` (kind `CLIENT`, which keeps
  `gen_ai.agent.id` and `gen_ai.provider.name`).
- **Tool execution**  -  span type `gen_ai.execute_tool`. Name `execute_tool {gen_ai.tool.name}`. Kind
  `INTERNAL`. Required: `gen_ai.operation.name` (= `execute_tool`), `gen_ai.tool.name`. Also
  `gen_ai.tool.call.id`, `gen_ai.tool.type`, `gen_ai.tool.description`, `gen_ai.agent.name`, `error.type`;
  opt-in `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`. `error.type` should also be set when the
  result object signals an error (Anthropic `is_error`, MCP `isError`).
- Well-known `gen_ai.operation.name` values: `chat`, `generate_content`, `text_completion`, `embeddings`,
  `realtime_inference`, `fetch_response`, `execute_tool`, `invoke_agent`, `invoke_workflow`,
  `invoke_runner`, `create_agent`, `plan`, `retrieval`, `user_speech`, and memory operations
  (`create_memory`, `search_memory`, `update_memory`, `upsert_memory`, `delete_memory`,
  `create_memory_store`, `delete_memory_store`).
- Well-known `gen_ai.provider.name` values include `anthropic`, `openai`, `gcp.gemini`, `gcp.gen_ai`,
  `gcp.vertex_ai`, `ollama`, `aws.bedrock`, `azure.ai.openai`, `azure.ai.inference`, `mistral`, `deepseek`,
  `groq`, `cohere`, `moonshot_ai`, `perplexity`, `x_ai`, `ibm.watsonx.ai`.
- Metrics (all Development): `gen_ai.client.inference.duration`,
  `gen_ai.client.inference.usage.input_tokens` / `.output_tokens` / `.cache_read.input_tokens` /
  `.cache_write.input_tokens` / `.reasoning.output_tokens` (counters),
  `gen_ai.client.inference.operation.input_tokens` / `.output_tokens` (histograms),
  `gen_ai.invoke_agent.duration`, `gen_ai.invoke_agent.inference_calls`, `gen_ai.invoke_agent.tool_calls`,
  `gen_ai.execute_tool.duration`. The old `gen_ai.client.token.usage` histogram and
  `gen_ai.client.operation.duration` for inference were replaced in v0.1.0.
- MCP conventions (`docs/mcp/README.md`, Development): spans `mcp.client` / `mcp.server`, name
  `{mcp.method.name} {gen_ai.tool.name}` (example `tools/call get-weather`) with
  `gen_ai.operation.name = execute_tool`.
- **Opt-in environment variable:**
  - Up to semantic-conventions v1.41.0 the spec said existing instrumentations "SHOULD introduce an
    environment variable `OTEL_SEMCONV_STABILITY_OPT_IN`" with value `gen_ai_latest_experimental`.
  - The standalone v0.1.0 changelog: "Remove the `OTEL_SEMCONV_STABILITY_OPT_IN` transition guidance for
    instrumentations using GenAI conventions v1.36.0 or earlier."
  - New Python instrumentation README (`opentelemetry-instrumentation-genai-openai`): "The latest
    experimental GenAI semantic conventions are used unconditionally; there is no environment variable to
    opt in or out." The older `opentelemetry-instrumentation-openai-v2` (PyPI 2.4b0, 2026-05-01, now only
    security-patched) still documents the variable.
  - Content capture is now controlled by `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT` with values
    `NO_CONTENT` (default), `SPAN_ONLY`, `EVENT_ONLY`, `SPAN_AND_EVENT`; the earlier
    `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` is deprecated but still read as a fallback.
- Python packages (PyPI, all uploaded 2026-12-16, Python >=3.11, Apache-2.0): `opentelemetry-util-genai`
  1.4b0 (`TelemetryHandler` with factory methods `inference`, `workflow`, `tool`, `embedding`, `retrieval`,
  `invoke_local_agent`), `opentelemetry-instrumentation-genai-openai` 1.4b0,
  `opentelemetry-instrumentation-genai-anthropic` 1.4b0, `opentelemetry-instrumentation-google-genai` 1.4b0;
  the repo also lists `opentelemetry-instrumentation-genai-ollama` (ollama >= 0.4.0, < 1) and
  `-openai-agents`, `-claude-agent-sdk`, `-langchain`. Core: `opentelemetry-api` / `opentelemetry-sdk` /
  `opentelemetry-exporter-otlp` 1.46.2 (2026-12-17, Python >=3.10);
  `opentelemetry-semantic-conventions` 0.67b2 (2026-12-17).

---

## 7. BrowserGym and AgentLab

Sources: https://github.com/ServiceNow/BrowserGym (README, LICENSE, source on `main`),
https://pypi.org/project/browsergym/ , https://pypi.org/project/browsergym-core/ ,
https://github.com/ServiceNow/AgentLab (README, source), https://pypi.org/project/agentlab/

- Latest release **0.14.3**, PyPI and GitHub **2026-01-20** (`browsergym`, `browsergym-core`,
  `browsergym-experiments`). `main` is at `__version__ = "0.14.4"` (unreleased). Licence Apache-2.0 (LICENSE:
  "Copyright 2024 ServiceNow"). 1,465 stars.
- Python: `browsergym` `requires-python >3.10`; `browsergym-core` `>3.9`.
- **Dependency pins of `browsergym-core` 0.14.3 (PyPI metadata):** `playwright==1.44`, `gymnasium>=0.27`,
  `numpy>=1.14`, `pyparsing>=3`, `pillow>=10.1`, `beautifulsoup4>=4.12`, `lxml<6.0.0,>=4.9`,
  `mcp[cli]>=1.6.0`. Current Playwright is 1.66.1. The bundled `browsergym/utils/mcp_server.py` imports
  `from mcp.server.fastmcp import FastMCP`, the v1 import that the MCP SDK docs say fails on v2.
- **Custom task:** subclass `AbstractBrowserTask` (`browsergym/core/src/browsergym/core/task.py`).
  - `__init__(self, seed: int)` sets defaults `viewport {"width": 1280, "height": 720}`, `slow_mo 1000` ms,
    `timeout 5000` ms, `locale`, `timezone_id`.
  - classmethod `get_task_id()`.
  - abstract `setup(self, page: playwright.sync_api.Page) -> tuple[str, dict]` returns (goal, info).
  - abstract `validate(self, page, chat_messages: list[str]) -> Tuple[float, bool, str, dict]` returns
    (reward, done, message, info).
  - optional `cheat(page, chat_messages)` and `teardown()`.
  - Register with `register_task(id, task_class, task_kwargs={}, default_task_kwargs={},
    nondeterministic=True)`, which calls `gym.register(id=f"browsergym/{id}", ...)`; then
    `gym.make("browsergym/<id>")`.
- Environment: `BrowserEnv(gym.Env)` uses **sync** Playwright and launches its own browser with
  `pw.chromium.launch(...)` and a new context (extra arguments through `pw_chromium_kwargs`,
  `pw_context_kwargs`); it sets the test-id attribute to `bid`. No option was found to attach to an existing
  browser or CDP endpoint in the constructor (`task_entrypoint`, `task_kwargs`, `viewport`, `slow_mo`,
  `timeout`, `locale`, `timezone_id`, `tags_to_mark`, `headless`, `wait_for_user_message`,
  `terminate_on_infeasible`, `resizeable_window`, `record_video_dir`, `pw_chromium_kwargs`,
  `pw_context_kwargs`, `action_mapping`, `use_raw_page_output`, `pre_observation_delay`).
- **Action space:** `Unicode()`: a string of Python code calling high-level primitives, converted by
  `HighLevelActionSet().to_python_code`. Subsets: `chat` (`send_msg_to_user`), `infeas`
  (`report_infeasible`), `bid` (`scroll`, `fill`, `select_option`, `click`, `dblclick`, `hover`, `press`,
  `focus`, `clear`, `drag_and_drop`, `upload_file`), `coord` (`scroll_at`, `mouse_move`, `mouse_up`,
  `mouse_down`, `mouse_click`, `mouse_dblclick`, `mouse_drag_and_drop`, `mouse_upload_file`,
  `keyboard_down`, `keyboard_up`, `keyboard_press`, `keyboard_type`, `keyboard_insert_text`), `nav`
  (`go_back`, `go_forward`, `goto`), `tab` (`tab_close`, `tab_focus`, `new_tab`), plus per-benchmark sets
  and `custom`. Default subsets: `chat`, `infeas`, `bid`, `nav`, `tab`; `multiaction=True`.
- **Observation space** (dict): `chat_messages`, `goal`, `goal_object`, `open_pages_urls`,
  `open_pages_titles`, `active_page_index`, `url`, `screenshot`, `dom_object`, `axtree_object`,
  `extra_element_properties`, `focused_element_bid`, `last_action`, `last_action_error`, `elapsed_time`
  (with `use_raw_page_output=True`: a raw `page` instead of screenshot/DOM/AXTree).
- Agent interface (`browsergym/experiments/.../agent.py`): class `Agent` with `action_set`,
  `obs_preprocessor(obs)` and abstract `get_action(obs) -> tuple[str, AgentInfo]`;
  `AbstractAgentArgs.make_agent()` builds it; `EnvArgs(task_name, task_seed, max_steps, headless, ...)`.
- **AgentLab** plugs in on top: write an `AgentArgs` subclass (extends `bgym.AbstractAgentArgs`; optional
  `set_benchmark`, `set_reproducibility_mode`) and run
  `make_study(benchmark="miniwob" | Benchmark, agent_args=[...]).run(n_jobs=5)`; `benchmark` may be a
  `Benchmark` object (`name`, `high_level_action_set_args`, `is_multi_tab`, `supports_parallel_seeds`,
  `env_args_list`, `backends`). Results viewer: AgentXray.
  `agentlab` **0.4.2** (2026-01-20), Apache-2.0, "requires python 3.11 or 3.12" (`<3.13,>=3.11`), 669 stars;
  PyPI dependencies include `openai<2,>=1.7`, `browsergym>=0.7.1`, `torch>=2.2.2`, `ray[default]`,
  `gradio>=5.5`, `litellm>=1.75.3`.
- **Maintenance:** BrowserGym `main` had 13 commits on 2026-12-18 (bug fixes and CI hardening, for example
  "fix(core): clear page_history on reset and close (#436)") and a feature commit on 2026-11-18, but **no
  release since 2026-01-20**. AgentLab: last commit 2026-10-06, last release 2026-01-20.

*Inference:* depending on `browsergym-core` forces `playwright==1.44` on the whole harness and conflicts with
the current OpenAI guide's `playwright==1.61.0` and with `mcp` 2.x usage; AgentLab adds `openai<2` and
`torch`. A compatibility layer should be an optional extra in a separate environment, or a thin adapter that
mirrors the `setup`/`validate` signatures without importing BrowserGym.

---

## 8. Ollama

Sources: https://github.com/ollama/ollama (README, releases feed, `docs/` sources:
`docs/api/openai-compatibility.mdx`, `docs/capabilities/structured-outputs.mdx`,
`docs/capabilities/tool-calling.mdx`, `docs/api/usage.mdx`, `docs/context-length.mdx`, `docs/faq.mdx`,
`docs/api.md`), https://ollama.com/search?c=local&c=tools&s=8&o=popular and the library pages below.
(https://docs.ollama.com returned HTTP 403, Vercel checkpoint; the same docs were read from the repository.)

- Latest release **v0.40.25**, 2026-12-19 (releases feed). MIT. 191.1K stars. Python client `ollama` 0.6.5
  (PyPI 2026-12-03).

**Candidate models** (download sizes are the `llamacpp` block of each tag page, i.e. the GGUF build a
Linux CPU machine pulls; the pages also list a larger or different `mlx` build). All Q4_K_M.

| Tag | Family | Parameters | Download | Capabilities shown | Context | Licence on page | Page (updated) |
|---|---|---|---|---|---|---|---|
| `qwen3.5:9b` | Alibaba Qwen | 8.95B + 456M projector | 6.6 GB | vision, tools, thinking | 256K | Apache 2.0 | https://ollama.com/library/qwen3.5 (Oct 13, 2026) |
| `qwen3.5:4b` | Alibaba Qwen | 4.21B + 334M projector | 3.3 GB | vision, tools, thinking | 256K | Apache 2.0 | same |
| `gemma4:e4b` | Google Gemma | 7.52B + 478M projector | 6.6 GB | vision, tools, thinking, audio | 128K | Apache 2.0 | https://ollama.com/library/gemma4 (Oct 12, 2026) |
| `gemma4:e2b` | Google Gemma | 4.65B + 476M projector | 4.6 GB | vision, tools, thinking, audio | 128K | Apache 2.0 | same |
| `granite4.1:8b` | IBM Granite | 8.79B | 5.3 GB | tools (text only) | 128K | Apache 2.0 | https://ollama.com/library/granite4.1 (May 19, 2026) |
| `granite4.1:3b` | IBM Granite | 3.4B | 2.1 GB | tools (text only) | 128K | Apache 2.0 | same |
| `lfm2.5:8b` | Liquid AI | 8.47B (page text: "LFM2.5-8B-A1B") | 5.2 GB | tools, thinking (text only) | 125K | LFM Open License v1.0 | https://ollama.com/library/lfm2.5 (Oct 15, 2026) |
| `ministral-3:8b` | Mistral | 8.92B | 6.0 GB | vision, tools | 256K | Apache 2.0 | https://ollama.com/library/ministral-3 (Dec 13, 2025) |
| `llama3.2:3b` | Meta Llama | 3.21B | 2.0 GB | tools (text only) | 128K | Llama 3.2 Community License | https://ollama.com/library/llama3.2 (Sep 25, 2024) |

- Vision-capable in this list: `qwen3.5:9b`, `qwen3.5:4b`, `gemma4:e4b`, `gemma4:e2b`, `ministral-3:8b`.
- Over or near the budget: `gemma4:12b` (11.9B, 8.0 GB download), `nemotron-3.5-bolt:e4b` (7.9 GB,
  OpenMDW-1.1).
- **Purpose-built local browser agent:** `molmoweb2` (https://ollama.com/library/molmoweb2 , updated
  Dec 17, 2026): "Ai2's open browser agents, in four sizes from 2B to 27B, that complete tasks on websites
  by reading screenshots." Capability chip: **vision only (no `tools` chip)**. `molmoweb2:2b` 1.88B, 2.0 GB;
  `molmoweb2:4b` 4.21B, 3.4 GB; `molmoweb2:9b` 8.95B, 6.6 GB; Apache 2.0. Needs Ollama 0.40.24 or later; the
  page drives it through https://github.com/allenai/molmoweb (an agent server speaking the OpenAI-compatible
  endpoint, trained on a 1280x720 viewport). Task success on Online-Mind2Web as reported by Ai2 on that
  page: 2B 45.1%, 4B 60.3%, 9B 66.8%, 27B 75.3%.
- UNVERIFIED: runtime RAM per model. The library pages give download sizes only; memory grows with the
  context length. Tool-calling quality and tokens/second on a CPU were not measured (nothing was installed).

**API facts**
- OpenAI-compatible endpoint: `base_url='http://localhost:11434/v1/'` with `/v1/chat/completions`,
  `/v1/completions`, `/v1/models`, `/v1/embeddings` and `/v1/responses` ("Only the non-stateful flavor is
  supported", no `previous_response_id`). Chat completions supports streaming, JSON mode, vision (base64
  images only, **not image URLs**), `tools`, `response_format`, `seed`, `stream_options.include_usage`,
  `reasoning_effort`. **Not supported: `tool_choice`**, `logit_bias`, `user`, `n`, logprobs.
- Structured outputs: native API field `format`, either `"json"` or a JSON schema object (for example
  `format=Model.model_json_schema()`); "Structured outputs work through the OpenAI-compatible API via
  `response_format`". Note on the page: "Ollama's cloud currently does not support structured outputs."
- Tool calling (native `/api/chat`): `tools` array in the request, `message.tool_calls` in the response,
  results sent back as `{"role": "tool", "tool_name": ..., "content": ...}`; parallel calls and streaming
  are documented.
- Token counts in responses: `prompt_eval_count` (input tokens), `eval_count` (output tokens),
  `prompt_eval_cached_count` (prompt tokens read from cache), plus `total_duration`, `load_duration`,
  `prompt_eval_duration`, `eval_duration` in nanoseconds; in streaming they are in the final chunk
  (`done: true`).
- **Context length:** "By default, Ollama uses a context window size of 4096 tokens" (FAQ); the
  context-length page: "< 24 GiB VRAM: 4k context" and "Tasks which require large context like web search,
  agents, and coding tools should be set to at least 64000 tokens". Set it with
  `OLLAMA_CONTEXT_LENGTH=... ollama serve`, `options.num_ctx` on the native API, or a Modelfile
  (`PARAMETER num_ctx`), which is the only route for the OpenAI-compatible API.
- Other server settings: `keep_alive` default `5m` (`OLLAMA_KEEP_ALIVE`), `OLLAMA_NUM_PARALLEL` (default 1
  outside MLX), `OLLAMA_MAX_LOADED_MODELS` (default 3 for CPU inference), bind `127.0.0.1:11434`
  (`OLLAMA_HOST`), `OLLAMA_NO_CLOUD=1` disables cloud features.

---

## 9. What did not load, and what stays UNVERIFIED

- `web.archive.org`: connection timeouts and fetch errors. No archived
  copy was opened.
- `developers.openai.com`: plain HTML requests return HTTP 403 (Vercel Security Checkpoint). The `.md`
  variant with `Accept: text/markdown` returned 200; all OpenAI facts come from those markdown pages.
- `openai.com/api/pricing/`: redirects to plan pricing, no token prices.
- `docs.ollama.com`: HTTP 403 (Vercel checkpoint). Read the same documents from `ollama/ollama/docs` on
  GitHub.
- `docs.browser-use.com`: `llms.txt` and the cloud models page loaded on the first attempt; the
  open-source `browsers` and `observability` pages returned HTTP 403 on the second.
- GitHub REST API: unauthenticated rate limit ran out; later star counts come from repository page JSON and
  commit dates from the `commits/main.atom` feeds.
- UNVERIFIED items: Anthropic SDK toolset guides in the SDK repository (linked, not opened); OpenAI
  "computer use integration" guide and Agents API hosted-browser guide (not read); Google's
  `computer-use-preview` reference repository (not opened); licences of the Together-hosted weights;
  runtime RAM, CPU speed and tool-calling reliability of the Ollama models; whether Stagehand has any
  ready-made Ollama integration (the v4 models page names none); which five providers Stagehand treats as
  first-class (the page says "one of the five"; they are not listed here).
