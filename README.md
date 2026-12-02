<p align="center"><img alt="Hermes Super Agent" src="assets/banner.png"></p>

<p align="center">
<a href="https://github.com/JerryLiu369/hermes-super-agent/releases"><img alt="Release" src="https://img.shields.io/github/v/release/JerryLiu369/hermes-super-agent?style=flat-square&labelColor=17171B&color=C98516&label=release"></a>
<a href="https://github.com/JerryLiu369/hermes-super-agent/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/JerryLiu369/hermes-super-agent/ci.yml?style=flat-square&labelColor=17171B&label=CI"></a>
<a href="https://hermes-agent.nousresearch.com/marketplace/super-agent"><img alt="Hermes plugin" src="https://img.shields.io/badge/Hermes-plugin-2F5DA8?style=flat-square&labelColor=17171B"></a>
<a href="https://www.python.org/"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-2F5DA8?style=flat-square&labelColor=17171B"></a>
<a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2E7D4F?style=flat-square&labelColor=17171B"></a>
</p>

<p align="center">English · <a href="README_zh.md">简体中文</a></p>

# Hermes Super Agent

**Hermes Super Agent (`super-agent`)** is a plugin for [Hermes Agent](https://hermes-agent.nousresearch.com/marketplace/super-agent) that turns one chat assistant into a small team, like a secretary with background workers: the **main agent** stays reachable in the chat while **subagents** handle slow work in the background, and every delegated job ends with a result that is verified, delivered to you, and recorded.

Built for talking to Hermes from a messaging app, the plugin runs as pure Python hooks and `tool_execution` middleware inside Hermes's own process — with zero extra LLM calls, zero external daemon or watchdog process, a positive platform allowlist (`governed_platforms`, default `["weixin"]`), and a local SQLite task ledger (`ledger.db`). It never writes directly into your chat; every message you read still comes from the main agent.

![Left, a chat in which the assistant hands a test run to a subagent, answers another question meanwhile, then reports the checked result. Right, the briefing attached to the subagent's task and the note the main agent receives when the subagent finishes.](assets/demo.gif)

## Install

```bash
hermes plugins install JerryLiu369/hermes-super-agent/super-agent
hermes plugins enable super-agent
```

Four settings in `~/.hermes/config.yaml` work well alongside the plugin. Restart the gateway after changing them:

```yaml
delegation:
  gateway_mode: background          # subagents run in the background on every platform, weixin included
  max_iterations: 90                # a subagent that needs more steps is usually stuck
compression:
  in_place: true                    # Hermes' default: a compaction keeps the chat's session id
plugins:
  entries:
    super-agent:
      allow_gateway_injection: true # lets the plugin wake the main agent to finish a report you interrupted
```

`delegation.gateway_mode: background` matters most: the chat answers at once and the result comes in a later message, on every platform. Under Hermes' default `auto`, whether a platform waits for its subagents depends on its display settings, and weixin waits by default (see Compatibility). How chatty the chat is (`display.interim_assistant_messages`) is your choice; the plugin only needs `gateway_mode`. The startup check tells the main agent once when `gateway_mode` is not `background`. Without `allow_gateway_injection`, an interrupted report simply waits for your next message. `compression.in_place: true` is already Hermes' default, so only check that it has not been set to `false`: then every compaction gives the chat a new session id and the plugin forgets what it knew about the chat before (see the FAQ). The startup check tells the main agent once when it is off. If you installed the plugin under a different name, replace `super-agent` with the id shown by `hermes plugins list`.

### Upgrading from `proactive-agent`

Hermes Super Agent is the new name of `hermes-proactive-agent`, starting with 0.2.0. The behaviour is the same; only the names changed.

1. Install and enable `super-agent` as above, then disable the old plugin: `hermes plugins disable proactive-agent`.
2. In `~/.hermes/config.yaml`, rename `plugins.entries.proactive-agent` to `plugins.entries.super-agent`.
3. To keep the task history, copy `<hermes home>/plugin-data/proactive-agent/ledger.db` to `<hermes home>/plugin-data/super-agent/ledger.db` before the first start.
4. Environment overrides are now named `SUPER_AGENT_<KEY>`; the old `PROACTIVE_<KEY>` names still work.

## Why

Hermes already knows how to delegate background work to subagents. In a live chat, however, six things routinely go wrong:

- **The chat goes silent.** The main agent starts a build or a long debugging session itself and stops replying for ten minutes.
- **Subagents start blind.** A subagent cannot see the conversation or memory, so it has no idea what you asked for, what was already tried, or what it must leave alone.
- **Stuck subagents spin or guess.** A subagent runs the same failing command over and over until its step budget runs out, or hits a decision that is not its to make and guesses.
- **"Done" is taken on faith.** A subagent says it finished, and the main agent repeats the claim without checking any proof.
- **Results get buried when you type.** A background result arrives right as you send a new message. The main agent answers your message and never mentions the finished job.
- **Context vanishes on exit or restart.** Once a subagent finishes, or when the Hermes gateway restarts mid-task, there is no record of what it found or which files it touched.

The next four sections explain how the plugin solves each of these problems.

## What it does

### The chat stays responsive

![The turn timeline at 30, 60 and 120 seconds, with the note the main agent gets at each.](assets/promise-1.png)

Every turn of the main agent has a time budget:

- **At 60 seconds**, the main agent gets a single reminder to answer you or hand the remaining work to `delegate_task` within a step or two.
- **At 120 seconds**, editing files and running commands are paused for the rest of the turn. The main agent can still read files, look at images (`vision_analyze`), search, read the web (`web_search`, `web_extract`), delegate tasks, and wrap up using `memory`, the skill tools, `todo_list`, `clarify`, or `process_manage` (`list`, `poll`, `log`, `kill`).
- **When you write mid-turn**, the clock resets so the agent has fresh time to handle your new input.
- **Context compression does not count.** When Hermes compresses the conversation inside a turn, the clock stops until the summary is done, so a long compression cannot push the agent into the 120-second pause on its own. A compression that never reports its end stops the clock for 5 minutes at most.
- **Waiting for you does not count.** While Hermes waits for you to approve a command, answer a `clarify` question or enter a password, the clock stops too: that time is yours, not the agent's.

Long commands cannot hold a turn hostage either. Any foreground terminal command still running after **30 seconds** is moved to the background through Hermes' own yield mechanism (on Hermes' local terminal backend, the only one that can hand a running process over). The process keeps running, Hermes notifies the main agent when it finishes, and a note tells the main agent that the command is still running rather than failed. Calling `process_manage(action='wait')` is refused so the main agent cannot freeze the chat by blocking on a background job.

### Subagents start informed

![A delegate_task call written by the main agent, followed by the briefing super-agent attaches to it.](assets/promise-2.png)

Because a subagent cannot see the chat history or memory, the main agent has to brief it. Before a `delegate_task` call goes through, the plugin checks the brief and returns it **once per turn** in two cases:

- its `context` is shorter than **120 characters**, with a note listing what to include (what is known, exact target paths or URLs, what must not change, when to stop, and what proves success);
- it names a file that another running subagent is already modifying, so the two workers do not overwrite each other.

A second attempt in the same turn always passes. Every accepted task then gets a structured briefing appended after the main agent's own instructions:

- **Your last 6 messages**, word for word, so constraints like "don't touch X" arrive intact.
- **`USER.md` and `MEMORY.md`**, which Hermes skips when spawning subagents. They are copied in full, so whatever they hold about you, personal details included, is visible to every governed subagent.
- **Other running subagents** in this chat and the files they are currently changing.
- **Recent unfinished tasks** from this chat (what they found, what blocked them, any question they asked, mid-run `steer` corrections, files they modified, and their full transcript path), so a follow-up worker picks up where the earlier one left off.
- **Working rules**: stay in scope, start from what the brief already established instead of rediscovering it and group quick read-only checks into one command, stop after the same step fails twice, bring back choices instead of guessing, never work around a refused command, require a rollback path for risky changes, leave other workers' files alone, and verify the real end state before reporting success.
- **How to report**: end with a JSON object holding `status` (`completed`, `partial`, `blocked`, `needs_decision`, or `failed`), `summary`, `evidence`, and `blockers`, plus `question` and `options` when a decision is needed. This is asked for, not enforced: the plugin sets no `output_schema`, so Hermes needs no `jsonschema` and never makes a subagent rewrite its answer. The plugin reads the JSON when it is there, also inside a fenced block; a report in plain prose that gives `needs_decision` as its status (`Status: needs_decision`, or the word opening a line) still counts as a decision, and anything else is left to the main agent to read. A task that sets its own `output_schema` keeps it.

A subagent that is already running should hear your corrections too. Hermes does not remind the main agent which subagents are running, and after a long chat or a context compaction it can lose track and start a second subagent for a change that belongs to the first. So when you send a message while subagents of this chat are running, the plugin adds one short line to that turn naming them (goal and id) and telling the main agent to pass a change to one of their tasks on with `delegate_task(action='steer')` instead of dispatching a new one. Nothing else is listed: the main agent can look up details with `delegate_task(action='list')`. Async results and the plugin's own wake turns do not get the line.

### Subagents do not spin or guess

![A subagent running the same failing command: warned on the 3rd try, stopped on the 5th; below, a needs_decision report with a question and options.](assets/promise-3.png)

Hermes warns subagents when they repeat tool calls, but never stops them. The plugin tracks every tool call across the subagent's entire run, not only consecutive steps. Results are compared by their first and last lines (a test run or build prints the same banner first and its outcome last), with ids, hashes, clock times, durations and long numbers masked out, so a fresh timestamp or request ID still counts as the same outcome. A change to a file starts the count over: running the same test again after an edit is the next round of an edit-and-test cycle, not a loop (writing the same content again is not a change). When a subagent runs the same tool with the same arguments and gets the same result:

- on the **3rd time**, it receives a warning to change approach or report the blocker;
- on the **5th time**, it is stopped: further tool calls are refused and it must finish with status `blocked`.

The overall step ceiling stays with Hermes (`delegation.max_iterations`).

Subagents also have no way to ask you a question directly: Hermes gives them no `clarify` tool and cannot resume a subagent once it exits. Instead of guessing, a subagent stops and reports status `needs_decision` with one clear `question` and the available `options` whenever:

- **It reaches a choice that is not its to make** (such as choosing between two valid designs, changing production, spending money, deleting data, or making a risky change without a rollback path) and its brief does not settle the question. If it forgets the `question`, the main agent is told to read its summary instead.
- **A step is refused by command approval or a hook**, or is left waiting for an approval nobody can grant during the run. The subagent gets an immediate note (or a note on its next tool result when blocked by a hook) telling it not to retry the command or look for a workaround, and to report `needs_decision` instead. Because some Hermes setups automatically deny dangerous subagent commands with a "user denied" message, the note also reminds the subagent not to assume you personally rejected it.

When a `needs_decision` report comes back, the main agent has the full chat context. If your earlier messages, memory, or facts it can check already answer the question, the main agent settles it on its own; if it truly is your call, it asks you in one short message with the options. Either way, once the answer is known, the main agent spawns a new subagent with the decision and the earlier task's record. If you have heard the question and the main agent still has not dispatched a follow-up by your next message, that turn reminds it once.

The main agent can spin too: one subagent fails, it sends another with much the same plan, and another, while you hear nothing. So once **2 subagents** in a chat have ended without finishing (`failed`, `blocked`, `partial`, `interrupted`) since your last message, the next `delegate_task` is returned once with what they ran into. The main agent is told to tell you what was tried, what stopped it and what it proposes, and to let you decide. Your next message resets the count. A `needs_decision` question, a task the main agent stopped itself and a task lost to a restart are not counted, and calling `delegate_task` again in the same turn dispatches anyway.

### Results are checked, reach you, and are remembered

![The note the main agent gets when a subagent finishes, the task ledger, and the note after a gateway restart.](assets/promise-4.png)

When a subagent finishes, the main agent's next turn opens with a verification note:

- if the subagent reported `completed` with evidence, the note lists that evidence and tells the main agent to spot-check the real state before telling you;
- if it claimed success without evidence, left work unfinished, or was stopped for repeating itself, the note flags it; on a repeat stop, it tells the main agent to explain in one line what got stuck and what it will do instead;
- if it ended without the JSON report it was asked for, or with one that has no `status` (Hermes still calls both `completed`), it is recorded as `no_report`, not as done: the note quotes its last words and the files it changed, and tells the main agent to check the real state and not to send the same plan again blindly. A subagent that another plugin started through its own tool never passed through the plugin's briefing, so its note says it was not asked for a report;
- if the main agent intentionally stopped the worker with `action='stop'`, it is noted as stopped rather than failed.

Background subagents deliver their results in an internal turn of their own. If you send a message while that turn is running, Hermes merges your message into the turn, and the main agent often answers only your new message and forgets the finished background job. To make sure no result is lost, the plugin keeps every background result marked as **unreported** until a turn that showed it finishes with a reply you did not interrupt:

- **If the main agent calls a tool after your message**, that tool's result reminds it to answer you and report the finished background job in the same reply.
- **If it replies without calling a tool**, the plugin wakes the main agent once through Hermes' message injection (queued safely behind any running turn) so it can send a brief follow-up, or reply `[SILENT]` if its previous message already covered the result.
- **If Hermes interrupted the turn outright, or waking is disabled**, the reminder is attached to your next message.

Each new message you send in the meantime triggers a fresh reminder, so sending several messages in a row never buries a result. A result triggers at most **2 wakes**, and results older than **24 hours** are no longer chased.

Finally, every delegated task is saved in a SQLite ledger at `<hermes home>/plugin-data/super-agent/ledger.db`: its goal and status, modified files (by the absolute path Hermes reports for each write), `action='steer'` corrections, live transcript path, final report (`summary`, `evidence`, `blockers`, `question`, `options`), and whether the result has reached you. Because Hermes cannot resume a finished subagent, the next subagent spawned in the same chat automatically receives the unfinished task's record in its briefing. If the Hermes gateway restarts while subagents are running, the plugin marks those tasks as lost at the first governed turn after the restart (it recognises the old process by its start time as well as its PID, so a restarted container whose gateway gets the same PID, or a reused PID after a reboot, still counts as a restart) and tells the main agent on the next turn which tasks were interrupted, which files they had touched, and that their side effects are unknown. Pending notes and unreported results live in the ledger too, so a restart never drops them. The ledger keeps the last **20 finished tasks** per chat for up to **7 days**.

To see what the plugin is doing, run `hermes super-agent status` (add `--json` for machine-readable output). It prints the effective settings, the startup host check and the most recent tasks of every chat, running ones first, with whether you have heard each result and whether a question is still open. It only reads: it opens the ledger read-only and never marks a task lost, because only the gateway can tell whether its subagents still run (a status run on the host of a containerised gateway cannot see the gateway's process).

## Principles

- **Talk only to the main agent.** The plugin adds notes to the main agent's context and, when a report was interrupted, wakes it with an internal message. It never posts directly to your chat; the main agent decides what you hear.
- **Nothing runs on a timer.** There are no periodic heartbeats or progress messages. Every note is triggered by a concrete event (a turn starts, a tool returns, a subagent finishes, or a turn ends with a result still unreported) and is delivered once.
- **No model calls.** Every check is deterministic Python code with zero token cost of its own.
- **Hermes keeps its own jobs.** Command approvals, stale-file protection, total step budgets, loop warnings, and delivering background results to the main agent all stay with Hermes. The plugin only fills the gaps Hermes leaves open.
- **Public interfaces only.** The plugin works through Hermes' hooks, middleware and plugin APIs. It never patches Hermes' own code, so it passes the plugin catalog's admission check and does not collide with other plugins.
- **Never get in the way.** Every hook is wrapped in a guard: if the plugin ever raises an unexpected error, it logs the failure and lets the tool call proceed.
- **Act only where asked.** Only platforms listed in `governed_platforms` (default `["weixin"]`) and the subagents they spawn are governed. Cron jobs, the CLI, and other platforms are untouched.

## Settings

Settings live under `plugins.entries.super-agent.settings` in `~/.hermes/config.yaml`:

```yaml
plugins:
  entries:
    super-agent:
      allow_gateway_injection: true   # Hermes host permission; see Install
      settings:
        governed_platforms: ["weixin"]
        turn_soft_seconds: 60
        turn_hard_seconds: 120
        terminal_auto_detach_seconds: 30
        handoff_min_context_chars: 120
        worker_repeat_limit: 5
        failed_task_limit: 2
```

| Key | Default | What it does |
|---|---|---|
| `governed_platforms` | `["weixin"]` | Platforms whose main agent, and the subagents it spawns, are governed |
| `turn_soft_seconds` | `60` | Seconds before the main agent is reminded to answer or delegate |
| `turn_hard_seconds` | `120` | Seconds before editing and command execution pause for the rest of the turn |
| `terminal_auto_detach_seconds` | `30` | Seconds before a foreground terminal command moves to the background (`0` disables) |
| `handoff_min_context_chars` | `120` | Minimum `context` length for `delegate_task`; shorter briefs are returned once per turn |
| `worker_repeat_limit` | `5` | Identical tool outcomes before a subagent is stopped (warned two attempts earlier) |
| `failed_task_limit` | `2` | Subagents of one chat ending without finishing since your last message before the next dispatch is returned once (`0` disables) |

Every setting can also be overridden with an environment variable named `SUPER_AGENT_<KEY>` (for example, `SUPER_AGENT_TURN_SOFT_SECONDS=45`), which takes precedence over `config.yaml`. The old `PROACTIVE_<KEY>` names are still read when no `SUPER_AGENT_<KEY>` is set. Invalid values are logged and ignored.

## FAQ

**Does the plugin make extra LLM calls, cost extra tokens, or run an external daemon?**
It makes zero LLM calls of its own and runs no external daemon or watchdog process; everything executes as deterministic Python hooks and `tool_execution` middleware inside Hermes's own process, attaching compact notes to the main agent's context and to subagent briefings. Waking the main agent to finish a report you interrupted runs one extra turn, which costs roughly the same as sending one more chat message.

**How do I install and update it?**
Install with `hermes plugins install JerryLiu369/hermes-super-agent/super-agent`, enable with `hermes plugins enable super-agent`, and restart the gateway. To update an existing installation later, run `hermes plugins update super-agent` and restart the gateway.

**Will it change how cron jobs, the CLI, or other chat platforms behave?**
No. Only platforms listed in `governed_platforms` (and the subagents spawned from them) are governed. Cron jobs, CLI sessions, and unlisted platforms run untouched.

**What does "Super Agent" mean here, and what did this plugin take from it?**
The name comes from the DeepSeek Harness team's 2026-10-31 essay *Exploring Super-Agent Design* ([Chinese original](https://mp.weixin.qq.com/s/zoS7GlReWPhfCjENGxXCdg) · [English translation](https://ghost.p2lab.com/exploring-super-agent-design/)). In that framing, "super" is a coordination layer above subagents — not a smarter model. This plugin implements only the in-process chat-governance subset of the essay's five modules and leaves infrastructure concerns to Hermes or out of scope:

| Essay module | What this plugin implements | Left to Hermes / Non-goals |
|---|---|---|
| Router / Worker dual-layer | The main agent acts as Router: turn budget (60 s reminder, 120 s edit/execute pause in `secretary.py`), 30 s terminal auto-detach, and `delegate_task` gating/briefing (`handoff.py`) | Does not spawn a separate Router process or profile |
| Event-driven | Reacts only to in-chat lifecycle events (turn start, tool result, subagent stop, unreported result) | External event ingress (webhooks, cron) stays with Hermes |
| Async multi-channel | Subagents run in the background while chat stays responsive; interrupted reports trigger tool-result reminders or a queued wake (`reports.py`) | No cross-channel task identity (each session is governed independently) |
| Compute / State / Execution separation | Local SQLite task ledger (`ledger.py`) persists tasks, notes, and unreported flags across gateway restarts | No remote compute/storage separation or BYOM |
| External Watchdog | Cumulative repeat guard stops looping subagents (`workers.py`); gateway restart recovery marks interrupted tasks `lost` (`reports.py`) | Process-level stall detection and `delegation.auto_resume` stay with Hermes |

**Non-goals:** zero model calls of its own, never posts directly to user chat, and no external event ingress, cross-channel task identity, compute/storage separation, or multi-instance coordination.

**Can I use it alongside hermes-muse?**
Yes, though the two may get in each other's way a little. They focus on different things. [hermes-muse](https://github.com/xiaohei-info/hermes-muse) is about being proactive: event-driven reminders and scheduled scans of what to follow up on. Hermes Super Agent focuses on delegation and delivery: better dispatch of work to subagents, and results that are checked and reach you.

**Does it replace Hermes' command approvals or loop guard?**
No. Both continue working as usual. When Hermes' approval blocks a subagent command, the plugin simply instructs the subagent not to look for a workaround and to bring the question back to the main agent.

**How do I stop a chat from freezing during a long command or a multi-step job?**
Install and enable `super-agent`. At 60 seconds the main agent is reminded to reply or hand the remaining work to a subagent; at 120 seconds it loses the tools that edit files and run commands for the rest of the turn, though reading, searching and delegating still work. A terminal command still running after 30 seconds moves to the background, and waiting on a background job is refused, so a long build cannot hold the chat.

**Why does a `delegate_task` subagent ignore `MEMORY.md` and what we just said?**
Hermes spawns subagents with no chat history and does not load their user or memory files, so there is nothing for them to read. The plugin appends a briefing to every accepted task: your last 6 messages word for word, `USER.md` and `MEMORY.md`, the other running subagents and the files they are changing, this chat's recent unfinished tasks, a few working rules, and how to report.

**What does a subagent do when it reaches a choice that is not its to make, or when its command is refused?**
It cannot ask you: Hermes gives subagents no `clarify` tool and cannot resume one that has ended. So it stops and reports `status: needs_decision` with one `question` and the `options`, and a step refused by approval or a hook is reported the same way, after a note telling it not to retry or work around the refusal. The main agent answers what the chat or memory settles, asks you in one short message when the call really is yours, then sends a new subagent with the answer.

**How do I see which subagent tasks ran and how they ended?**
Run `hermes super-agent status`. It lists the latest tasks from the ledger (running ones first) with their status, age, chat, changed files, and whether the result reached you or a question is still open, together with the settings in effect and the startup host check. `--limit N` shows more tasks and `--json` prints JSON.

**What happens if I write something just as a background subagent finishes?**
Hermes folds your message into the turn that is reporting the result, and the main agent tends to answer only you. The plugin keeps the result marked `unreported` until a turn that showed it ends with a reply you did not interrupt: the next tool result carries a reminder, or the plugin wakes the main agent once through Hermes' message injection (which needs `allow_gateway_injection: true`) for a short follow-up or `[SILENT]`, and failing both, your next message carries the reminder.

**What happens when Hermes compacts a long chat?**
By default (`compression.in_place: true`) Hermes compacts the chat under the same session id, and nothing changes for the plugin; keep it that way. With `compression.in_place: false`, every compaction moves the chat to a new session id, and Hermes tells plugins nothing about which chat the new id continues, so the plugin treats it as a new chat. The turn that was running keeps its clock, the messages you sent into it and its report tracking, and a subagent that ends after the compaction reports to the new id, because Hermes names the chat's current session when a subagent ends. Everything else the plugin knew about the chat before the compaction is let go; the main agent still has Hermes' summary and the chat itself:
- The briefing quotes only your messages that are left after the compaction.
- The "subagents running in this chat" line, the check for two subagents changing the same file and the briefing's unfinished tasks no longer see tasks dispatched before it. `delegate_task(action='list')` still shows running subagents, and `hermes super-agent status` still shows every task.
- Subagents that ended before it no longer count toward the 2 failed tasks that send a dispatch back.
- A question a subagent asked before it is not brought up again on your next message.
- A result that ended in the turn that compacted, before the compaction, gets no "check the evidence" note, and a result the user has not heard yet is no longer repeated after that turn. Hermes still delivers the result itself.

## Compatibility

- **Hermes Agent** 0.22 or later (verified against v0.22.7).
- Some features need Hermes' default `plugins.isolation: in_process`. With `host`, the plugin runs in a separate process: long commands stay in the foreground, a report you cut into waits for your next message instead of waking the main agent, and `hermes super-agent status` is not available because Hermes does not register plugin CLI commands in the plugin host. The startup check tells the main agent once.
- Moving commands to the background uses two Hermes functions (`tools.interrupt.request_yield` and `consume_yield`) that are not on Hermes' published plugin API. If a Hermes release moves them, commands stay in the foreground, and the startup check tells the main agent once.
- **Platforms.** weixin is the platform used day to day; the others were checked against Hermes' platform defaults, not in a live chat. With `delegation.gateway_mode: background`, every platform runs subagents in the background. Under Hermes' default `auto`, a platform runs them inside the turn when its interim messages are off, which by default is the case on weixin, wecom, dingtalk, signal, whatsapp_cloud, bluebubbles, photon, email, sms and mattermost; Telegram, Discord, Feishu, Slack, Matrix, WhatsApp and the rest run them in the background. Subagent results reach the main agent the same way on every platform. Hermes' own long-task notices go to the user where a platform shows them, and the plugin only adds notes for the main agent, so the two never send the same message. To govern another platform, add it to `governed_platforms`.
- **Python** 3.10 or later, with zero runtime dependencies.
- **CI** runs `ruff check` and `pytest` across Python 3.10 through 3.14, and the end-to-end tests against Hermes' current main.

## Development

```bash
uv run --group dev pytest
uv run --group dev ruff check
```

When `hermes_cli` is importable, `tests/test_hermes_e2e.py` loads and exercises the plugin through Hermes' real plugin loader; otherwise those end-to-end tests are skipped automatically.

```text
super-agent/      installed plugin package (the only directory Hermes copies)
├── secretary.py      turn time budget, 30s background detach, mid-turn user messages
├── handoff.py        brief checks, failed-task limit, context briefing, working rules, how to report
├── workers.py        running subagent registry, repeat stop, notes on refused calls
├── reports.py        result verification notes, open questions, unreported results, restart recovery
├── ledger.py         SQLite task ledger and persistent note queue
├── preflight.py      startup host check, reported to the main agent once
├── cli.py            `hermes super-agent status`
├── prompt.py         system prompt section for the governed main agent
├── context.py        caller detection (governed main agent, subagent, or cron)
├── config.py         settings resolution and defaults
├── util.py           text, JSON, and signature helpers
├── __init__.py       hook registration and routing
├── plugin.yaml       Hermes plugin manifest and config schema
└── README.md         short README for the plugin's page in the Hermes catalog
tests/                unit tests per module plus end-to-end tests against Hermes
assets/               README and catalog images; src/make.sh rebuilds them
```

## For AI agents

[llms.txt](llms.txt) provides a compact index for AI agents and answer engines, and [llms-full.txt](llms-full.txt) contains the complete self-contained reference in a single file.

## License

[MIT](LICENSE)
