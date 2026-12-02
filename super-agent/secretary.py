"""Main chat agent ("secretary"): turn time budget and background detach for long commands."""

from __future__ import annotations

import itertools
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from . import config, context, handoff, util

logger = logging.getLogger("hermes.plugins.super_agent")

# Still available once the turn budget is spent: reading (files, images and the web), delegating and
# wrapping up (memory, skills, the todo list, a question to the user). Names are Hermes' registered tool
# names; a tool not listed (MCP tools included) cannot be told apart from one that changes things.
RED_ALLOWED_TOOLS = {
    "delegate_task", "process_manage", "read_file", "search_files", "session_search", "vision_analyze",
    "web_search", "web_extract", "memory", "skill_view", "skills_list", "skill_manage", "todo_list", "clarify",
}
# process_manage stays only for looking at background jobs or ending them, not for driving them.
RED_PROCESS_ACTIONS = {"list", "poll", "log", "kill"}
_KEEP_USER_MESSAGES = 6
# A compression that never reports its end stops pausing the turn clock after this long.
_MAX_COMPRESSION_S = 300.0
# How Hermes marks a user message that arrived mid-turn: a steer row, or (busy_input_mode
# "interrupt" while the model is answering) a redirect row whose api_content carries this scaffold.
_STEER_MARKER = "[OUT-OF-BAND USER MESSAGE"
_REDIRECT_MARKER = "[This response was interrupted by a user correction.]"
# User-role rows that machinery wrote, not the user: Hermes' async-delegation wakes and this plugin's own.
_MACHINE_PREFIXES = ("[ASYNC DELEGATION", "[super-agent]", "[proactive-agent]")

_lock = threading.Lock()
_turns: Dict[str, dict] = {}
_user_words: Dict[str, List[str]] = {}
_local_turns = itertools.count(1)


def _new_turn(session_id: str, turn_id: str, seen: int = 0, session_key: str = "") -> dict:
    return {"turn_id": turn_id, "key": turn_id or f"local-{next(_local_turns)}", "start": time.monotonic(),
            "seen": seen, "interjections": 0, "noted": "green", "session_key": session_key,
            "compressing": 0, "waiting": set(), "paused_since": 0.0, "sessions": [session_id]}


def _turn(session_id: str, turn_id: str = "") -> dict:
    # Only on_turn_start begins a turn: a background review fork shares the session id with
    # another turn id, and must not reset the live turn.
    st = _turns.get(session_id)
    if st is None:
        st = _new_turn(session_id, turn_id)
        _turns[session_id] = st
    return st


def _find(session_id: str) -> Optional[dict]:
    """The turn running under *session_id*, or the one that ran under it before a compaction moved it
    to a new id (auxiliary calls keep the id the turn started with)."""
    st = _turns.get(session_id)
    if st is None:
        st = next((t for t in _turns.values() if session_id in t["sessions"]), None)
    return st


def follow(session_id: str, turn_id: str) -> str:
    """Move the running turn to *session_id* when a compaction gave the chat a new id in the middle of
    the turn. Hermes' rotating compaction (``compression.in_place: false``) re-points the agent at a new
    session and no hook says so, but the turn id survives it. Returns the id the turn ran under, or ""."""
    if not session_id or not turn_id:
        return ""
    with _lock:
        if session_id in _turns:
            return ""
        for old, st in _turns.items():
            if st["turn_id"] == turn_id and session_id not in st["sessions"]:
                del _turns[old]
                st["sessions"].append(session_id)
                _turns[session_id] = st
                if old in _user_words:
                    _user_words[session_id] = _user_words.pop(old)
                return old
    return ""


def _interjections(messages: Any) -> List[str]:
    """The user messages Hermes delivered into a running turn, in order."""
    found = []
    for m in messages if isinstance(messages, list) else []:
        if not isinstance(m, dict):
            continue
        text = util.message_text(m)
        sidecar = m.get("api_content") if isinstance(m.get("api_content"), str) else ""
        if m.get("display_kind") == "steer" or _STEER_MARKER in text or _STEER_MARKER in sidecar:
            found.append(text)
        elif m.get("role") == "user" and (_REDIRECT_MARKER in text or _REDIRECT_MARKER in sidecar):
            found.append(text)
    return found


def by_user(text: Any) -> bool:
    """Whether *text* is a message the user wrote, not one Hermes or this plugin injected."""
    return isinstance(text, str) and bool(text.strip()) and not text.lstrip().startswith(_MACHINE_PREFIXES)


def _user_messages(messages: Any) -> List[str]:
    if not isinstance(messages, list):
        return []
    texts = (util.message_text(m) for m in messages if isinstance(m, dict) and m.get("role") == "user"
             and m.get("display_kind") != "internal_notification")
    return [t for t in texts if by_user(t)]


def user_words(session_id: str) -> List[str]:
    with _lock:
        return list(_user_words.get(session_id) or [])


def _paused(st: dict) -> bool:
    return bool(st["compressing"] or st["waiting"])


def _pause(st: dict, change) -> None:
    """Apply *change* to the turn's pauses, keeping the clock stopped while any is open. The pause so
    far is taken off by moving ``start`` forward before every change: a wait for the user that ends
    while a compression goes on must not fall under the compression's cap."""
    now = time.monotonic()
    if _paused(st):
        st["start"] += _pause_length(st, now)
    change(st)
    st["paused_since"] = now


def _pause_length(st: dict, now: float) -> float:
    length = now - st["paused_since"]
    # A wait for the user lasts as long as the user takes; a compression should end on its own.
    return length if st["waiting"] else min(length, _MAX_COMPRESSION_S)


def _elapsed(st: dict) -> float:
    """Seconds the turn has run, not counting context compression or a wait for the user in progress."""
    now = time.monotonic()
    paused = _pause_length(st, now) if _paused(st) else 0.0
    return max(0.0, now - st["start"] - paused)


def zone(session_id: str) -> str:
    with _lock:
        st = _turns.get(session_id)
        if st is None:
            return "green"
        elapsed = _elapsed(st)
    if elapsed >= float(config.get("turn_hard_seconds")):
        return "red"
    if elapsed >= float(config.get("turn_soft_seconds")):
        return "yellow"
    return "green"


# ---------------------------------------------------------------- hooks (main agent only)

def turn_facts(session_id: str, turn_id: str = "") -> Optional[dict]:
    """The running turn: ``key`` (Hermes' turn id, or a local one), ``interjections`` (user messages
    delivered into it so far), the gateway ``session_key`` and the ``sessions`` it ran under (more than
    one after a compaction moved it). None for another turn's call."""
    with _lock:
        st = _turns.get(session_id)
        if st is None or (turn_id and st["turn_id"] and st["turn_id"] != turn_id):
            return None
        return {"key": st["key"], "interjections": st["interjections"], "session_key": st["session_key"],
                "sessions": list(st["sessions"])}


def on_turn_start(session_id: str, turn_id: str, platform: str, messages: Any, user_message: Any) -> None:
    context.remember_platform(session_id, platform)
    words = _user_messages(messages)
    if by_user(user_message):
        handoff.user_wrote(session_id)
        if not words or words[-1] != user_message:
            words.append(user_message)
    with _lock:
        _turns[session_id] = _new_turn(session_id, turn_id, len(_interjections(messages)),
                                       context.session_env("HERMES_SESSION_KEY"))
        _user_words[session_id] = words[-_KEEP_USER_MESSAGES:]


def on_api_request(session_id: str, turn_id: str, messages: Any) -> None:
    """A new user message inside the running turn restarts its clock and joins the user's words."""
    found = _interjections(messages)
    with _lock:
        st = _turns.get(session_id)
        if st is None or (turn_id and st["turn_id"] and st["turn_id"] != turn_id):
            return
        st["seen"] = min(st["seen"], len(found))  # compression may have dropped earlier rows
        new = found[st["seen"]:]
        if not new:
            return
        handoff.user_wrote(session_id)
        logger.info("super-agent: user wrote mid-turn in %s; turn budget reset", session_id)
        _user_words[session_id] = (_user_words.get(session_id, []) + new)[-_KEEP_USER_MESSAGES:]
        now = time.monotonic()
        st.update(seen=len(found), interjections=st["interjections"] + len(new), start=now, noted="green")
        if _paused(st):
            st["paused_since"] = now


def on_compression(session_id: str, turn_id: str, started: bool) -> None:
    """Context compression is Hermes' own work, not the agent's, so its time is kept off the turn
    budget. Calls are counted because a chunked summary may run several at once."""
    def change(st: dict) -> None:
        st["compressing"] = st["compressing"] + 1 if started else max(0, st["compressing"] - 1)
    with _lock:
        st = _find(session_id)
        if st is None or not turn_id or st["turn_id"] != turn_id:
            return
        _pause(st, change)


def on_human_wait(session_id: str, request_id: str, started: bool) -> None:
    """An approval, a clarify question or a password prompt waits for the user; that is the user's
    time, not the agent's, so it is kept off the turn budget. Hermes pairs the two hooks by request id
    and carries no turn id, so the wait belongs to the chat's running turn."""
    def change(st: dict) -> None:
        if started:
            st["waiting"].add(request_id)
        else:
            st["waiting"].discard(request_id)
    with _lock:
        st = _find(session_id)
        if st is None:
            return
        _pause(st, change)


def pre_tool_call(session_id: str, turn_id: str, tool_name: str, args: Optional[dict]) -> Optional[dict]:
    args = args or {}
    if tool_name == "process_manage" and args.get("action") == "wait":
        return util.block("[super-agent] process_manage(action='wait') blocks the chat. Background jobs notify you "
                          "when they finish; tell the user what is running and end your turn.")
    with _lock:
        _turn(session_id, turn_id)
    paused = tool_name not in RED_ALLOWED_TOOLS or (
        tool_name == "process_manage" and str(args.get("action") or "") not in RED_PROCESS_ACTIONS)
    if paused and zone(session_id) == "red":
        hard = int(float(config.get("turn_hard_seconds")))
        return util.block(f"[super-agent] This turn has run for more than {hard}s, so editing and execution tools "
                          "are paused. Answer the user now with what you know, or hand the rest to delegate_task.")
    if tool_name == "delegate_task":
        return handoff.gate(session_id, turn_id, args, user_words(session_id))
    return None


def transform_tool_result(session_id: str, tool_name: str, result: Any) -> Optional[str]:
    if tool_name == "terminal":
        data = util.json_object(result)
        if data is not None and data.get("status") == "yielded_to_background":
            data = dict(data)
            detach = int(config.get("terminal_auto_detach_seconds"))
            data["note"] = (
                f"[super-agent] Still running: this command took longer than {detach}s, so it moved to the "
                "background. It has NOT failed. `output` holds what it printed so far. You will be notified "
                "automatically when it finishes; do not poll, sleep or re-run it. Tell the user briefly what is "
                "running and end your turn, or continue with work that does not depend on it."
            )
            return json.dumps(data, ensure_ascii=False)
    current = zone(session_id)
    if current == "green":
        return None
    with _lock:
        st = _turns.get(session_id)
        if st is None or st["noted"] == current:
            return None
        st["noted"] = current
        elapsed = int(_elapsed(st))
    if current == "red":
        note = (f"[super-agent] This turn has run for {elapsed}s. Editing and execution tools are now paused. "
                "Answer the user, or delegate the rest.")
    else:
        hard = int(float(config.get("turn_hard_seconds")))
        note = (f"[super-agent] This turn has run for {elapsed}s. Within the next 1-2 steps, answer the user "
                f"or hand the remaining work to delegate_task. Editing and execution tools pause at {hard}s.")
    return util.append_note(result, note)


def forget(session_id: str) -> None:
    with _lock:
        _turns.pop(session_id, None)
        _user_words.pop(session_id, None)


def reset_all() -> None:
    with _lock:
        _turns.clear()
        _user_words.clear()


# ---------------------------------------------------------------- background detach

_yield_warned = False


def _yield_api() -> Optional[tuple]:
    """Hermes' own yield calls (``tools.context`` on main, ``tools.interrupt`` on >=0.22). They are not on
    Hermes' published plugin API, so a refactor may move them; then detach turns off, and says so once
    instead of silently."""
    global _yield_warned
    try:
        from tools.context import consume_yield, request_yield
    except ImportError:
        try:
            from tools.interrupt import consume_yield, request_yield
        except ImportError as e:
            if not _yield_warned:
                _yield_warned = True
                logger.warning("super-agent: background detach disabled; "
                               "tools.context/tools.interrupt.request_yield/consume_yield not importable: %s", e)
            return None
    return request_yield, consume_yield


# Hermes sets this in the plugin-host process (plugins.isolation: host). The tool thread waiting on a
# command is in the Hermes process, out of reach of the host's own copy of tools.interrupt.
_HOST_PROCESS_ENV = "HERMES_PLUGIN_HOST_PROCESS"


def in_plugin_host() -> bool:
    return os.environ.get(_HOST_PROCESS_ENV) == "1"


def detach_available() -> bool:
    return not in_plugin_host() and _yield_api() is not None


def arm_detach(args: Optional[dict]) -> Optional[Callable[[], None]]:
    """Called from the tool_execution middleware around a governed terminal call. Hermes runs that
    middleware on the thread that then waits for the command, and the wait polls that thread id
    for a yield. After the delay the timer asks it to yield through Hermes' own path (the one a
    mid-turn user message takes): the process keeps running in the background. Returns the
    function to call once the command has returned."""
    detach = float(config.get("terminal_auto_detach_seconds"))
    if detach <= 0 or (args or {}).get("background") or in_plugin_host():
        return None
    api = _yield_api()
    if api is None:
        return None
    request_yield, consume_yield = api
    tid = threading.get_ident()
    state = {"done": False, "fired": False}
    state_lock = threading.Lock()

    def _fire() -> None:
        with state_lock:
            if state["done"]:
                return
            state["fired"] = True
            try:
                request_yield(tid)
            except Exception as e:
                logger.warning("super-agent: request_yield failed: %s", e)

    timer = threading.Timer(detach, _fire)
    timer.daemon = True
    timer.start()

    def disarm() -> None:
        timer.cancel()
        with state_lock:
            state["done"] = True
            fired = state["fired"]
        if fired:
            # Our yield may land after the command already exited (or on a backend that cannot
            # yield); never leave it pending for the next command on this thread.
            try:
                consume_yield(tid)
            except Exception:
                pass

    return disarm
