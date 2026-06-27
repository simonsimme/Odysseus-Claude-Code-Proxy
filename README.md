# Odysseus Claude Proxy

A local HTTP proxy that lets [Odysseus](https://github.com/pewdiepie-archdaemon/odysseus) talk to Claude Code instead of a local LLM. Point Odysseus at `localhost:11436` and you get full Claude access — including real tool calls and streaming — directly inside the Odysseus chat UI.

No separate Anthropic API key required. It piggybacks on the OAuth credentials already stored by Claude Code on your machine.

---

## What it actually does

Odysseus is built to speak OpenAI-compatible API (the kind that Ollama also speaks). This proxy sits between Odysseus and the real Anthropic API, translating on the fly:

- Converts OpenAI-format chat messages → Anthropic Messages API format
- Converts Anthropic responses back → OpenAI-format responses
- Handles streaming (SSE) properly in both directions
- Passes tool definitions through and maps tool call/result turns correctly

```
Odysseus UI  →  localhost:11436 (this proxy)  →  api.anthropic.com
```

---

## Dependencies

### 1. Claude Code CLI (required)

This is the main one. The proxy reads the OAuth credentials that Claude Code stores on your machine and uses them to talk to the Anthropic API. No Claude Code = no credentials = nothing works.

Install it from [claude.ai/code](https://claude.ai/code) (available as a terminal CLI, VS Code extension, or desktop app). The terminal CLI is what matters here.

After installing, log in once:

```bash
claude
```

That stores credentials at `~/.claude/.credentials.json`. The proxy reads that file directly — you never have to touch it yourself.

Verify it's working:

```bash
claude -p "hello"
```

If that prints a response, you're good.

### 2. Python 3.8+

The proxy is a single Python file with no third-party dependencies — pure stdlib. You almost certainly have this already.

```bash
python3 --version
```

### 3. Odysseus

Running separately, with its frontend accessible. See the [Odysseus repo](https://github.com/pewdiepie-archdaemon/odysseus) for setup.

---

## Running the proxy

```bash
python claude-proxy.py
```

The proxy starts on `http://localhost:11436`. You'll see per-request logs in the terminal.

To keep it running in the background:

```bash
nohup python claude-proxy.py &
```

---

## Plugging it into Odysseus

In Odysseus, go to **Settings → Models** (or the endpoint configuration) and add a custom endpoint:

| Field | Value |
|---|---|
| Base URL | `http://localhost:11436/v1` |
| API Key | anything (e.g. `dummy`) |
| Model | `claude-sonnet-4-6` or any model listed below |

Odysseus will fetch `/v1/models` on connect and show you the available Claude models.

---

## Available models

The proxy exposes these model IDs:

| Model ID | Notes |
|---|---|
| `claude-opus-4-8` | Most capable, slowest |
| `claude-sonnet-4-6` | **Default** — good balance |
| `claude-haiku-4-5-20251001` | Fast, cheap |
| `claude-3-7-sonnet-20250219` | Previous gen |
| `claude-3-5-sonnet-20241022` | Previous gen |
| `claude-3-5-haiku-20241022` | Previous gen |
| `claude-3-opus-20240229` | Previous gen |

If you request a model ID that isn't in this list, the proxy silently falls back to `claude-sonnet-4-6`.

---

## Available Odysseus tools

When connected through this proxy, Claude has access to all the tools Odysseus exposes to its models. These include:

**Shell & code execution**
`bash`, `python`, `read_file`, `write_file`, `edit_file`, `grep`, `glob`, `ls`, `get_workspace`

**Web**
`web_search`, `web_fetch`

**Documents & notes**
`create_document`, `edit_document`, `update_document`, `suggest_document`, `manage_documents`, `manage_notes`

**Email**
`list_emails`, `read_email`, `reply_to_email`, `send_email`, `archive_email`, `delete_email`, `mark_email_read`, `bulk_email`, `list_email_accounts`

**Calendar**
`manage_calendar`

**Memory & knowledge**
`manage_memory`, `trigger_research`

**Tasks & sessions**
`manage_tasks`, `update_plan`, `manage_session`, `create_session`, `list_sessions`, `send_to_session`, `search_chats`, `chat_with_model`

**Contacts**
`manage_contact`, `resolve_contact`

**Models & cookbook (local LLM serving)**
`list_models`, `download_model`, `serve_model`, `stop_served_model`, `list_served_models`, `tail_serve_output`, `list_downloads`, `cancel_download`, `search_hf_models`, `list_cached_models`, `list_cookbook_servers`, `list_serve_presets`, `serve_preset`, `adopt_served_model`

**MCP, endpoints & integrations**
`manage_mcp`, `manage_endpoints`, `manage_webhooks`, `api_call`, `app_api`

**UI & settings**
`ui_control`, `manage_settings`, `manage_skills`, `manage_tokens`, `pipeline`, `manage_bg_jobs`

**Misc**
`ask_user`, `ask_teacher`, `edit_image`

---

## ⚠️ Security warning

Odysseus exposes `bash` and `python` tools to the model. This means Claude can execute arbitrary shell commands on your machine without asking. That is extremely useful and also extremely dangerous if you give it a bad prompt or connect it to an untrusted Odysseus instance.

- Run this only on a machine you control
- Do not expose port 11436 to the network
- Be aware of what you're asking Claude to do

This is not a flaw in the proxy — it's the design. It's a power tool; treat it like one.

---

## Independent maintenance notice

This proxy is **not affiliated with or maintained by the Odysseus project**. It was built by reverse-engineering how Odysseus sends requests to its configured LLM endpoint.

Odysseus updates can and will break this proxy. If something stops working after an Odysseus update, check:

1. Whether the chat request format changed
2. Whether tool schema structure changed
3. Whether the endpoint paths changed (`/v1/chat/completions`, `/v1/models`, `/v1/slots`)

---

## Q&A

**Does it work?**
Maybe. It should. It works on the machine it was written on, which is the gold standard of software quality.

**What happens when I hit the rate limit?**
The Anthropic API returns a 429 and Odysseus gets an error response. No crash, just sadness and a message in the chat.

**Is this project free and open source?**
Yes. MIT licensed, source is all there is — one Python file.

**Can multiple people use this at once?**
One proxy serves one person. It reads your personal `~/.claude/.credentials.json`. Sharing it across users would share credentials, which is a terrible idea.

**Why not just use the Anthropic API key directly in Odysseus?**
You can and should, if you have one. This proxy exists for people who already have Claude Code and don't have a separate API key for Odysseus.

**Is this safe?**
See the security warning above. The short answer is: safe-ish, for a single user, on a local machine, with eyes open.

---

## License

MIT
