"""Claude headless runner: the `claude` CLI as a subprocess on the logged-in subscription (no API key).

Flags verified against `claude --help` (Claude Code 2.1.305) and live calls (docs/progress/B3a-reader.md):
  -p                       print mode, prompt on stdin
  --output-format json     one object: `structured_output` (with --json-schema), `result`, `is_error`,
                           `total_cost_usd`, `usage`
  --output-format stream-json --verbose --include-partial-messages
                           one JSON object per line. With --json-schema the model answers through a
                           StructuredOutput tool call, so deltas are `input_json_delta.partial_json` pieces of
                           the JSON object; without a schema they are `text_delta`. The last line is `result`.
  --json-schema <inline>   --model <full id>   --append-system-prompt <text>   --effort low|medium|high|xhigh|max
  --tools ""               text in, text out: never an agent with Bash/Read
  --no-session-persistence --disable-slash-commands --safe-mode
  never --bare             (it ignores the subscription login)
cwd is an empty temp dir. Errors: rate limit (backoff, 2 retries), auth expired (never), bad JSON (once),
timeout (once). Tests use FakeRunner and never start a process.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from .errors import BadOutput, ClaudeError, ClaudeTimeout, RateLimited, classify

logger = logging.getLogger(__name__)

MAX_STDIN_BYTES = 2 * 1024 * 1024
BASE_FLAGS = ["--tools", "", "--no-session-persistence", "--disable-slash-commands", "--safe-mode"]
DEFAULT_MODEL = "claude-haiku-5-5"


@dataclass
class RunResult:
    """output = parsed structured output (None for a plain-text call); cost/tokens as the CLI reports them.
    tokens_in counts every prompt token (fresh + cache writes + cache reads)."""
    output: dict | None = None
    text: str = ""
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    raw_usage: dict = field(default_factory=dict)


def resolve_claude_binary(env=None, which: Callable[[str], str | None] = shutil.which) -> str:
    """The real claude executable. On Windows `npm i -g` leaves a .cmd shim that cannot carry our argv safely
    (cmd.exe quoting and length limits), so use the claude.exe next to it. CLAUDE_BINARY overrides."""
    env = os.environ if env is None else env
    if env.get("CLAUDE_BINARY"):
        return env["CLAUDE_BINARY"]
    found = which("claude")
    if not found:
        return "claude"
    if found.lower().endswith(".exe") or os.name != "nt":
        return found
    real = os.path.join(os.path.dirname(found), "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
    return real if os.path.isfile(real) else found


def _result(payload: dict) -> RunResult:
    u = payload.get("usage") or {}
    tin = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return RunResult(output=payload.get("structured_output"), text=payload.get("result") or "",
                     cost_usd=float(payload.get("total_cost_usd") or 0), tokens_in=tin,
                     tokens_out=int(u.get("output_tokens") or 0), raw_usage=u)


def to_result(payload: dict, want_object: bool = True) -> RunResult:
    """A CLI `result` object -> RunResult. Raises ClaudeError subclasses."""
    if payload.get("is_error"):
        raise classify(f"{payload.get('result', '')} {payload.get('api_error_status', '')}")
    res = _result(payload)
    if want_object:
        if res.output is None:  # fall back to the text form
            try:
                res.output = json.loads(res.text)
            except (json.JSONDecodeError, TypeError) as exc:
                raise BadOutput(f"result text was not JSON: {exc}") from exc
        if not isinstance(res.output, dict):
            raise BadOutput("structured output was not an object")
    return res


def parse_json_result(stdout: str, want_object: bool = True) -> RunResult:
    """`--output-format json` stdout -> RunResult."""
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise BadOutput(f"stdout was not JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise BadOutput("stdout JSON was not an object")
    return to_result(payload, want_object)


class JsonFieldStreamer:
    """Turns partial_json pieces of a streamed JSON object into the growing decoded value of one string field
    (default "answer"). feed() returns only the new text. Holds back an incomplete escape sequence."""

    _ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", '"': '"', "\\": "\\", "/": "/"}

    def __init__(self, field: str = "answer"):
        self.field, self.buf, self.emitted = field, "", 0

    def _decoded(self) -> str:
        i = self.buf.find(f'"{self.field}"')
        if i < 0:
            return ""
        i = self.buf.find(":", i)
        if i < 0:
            return ""
        i = self.buf.find('"', i)
        if i < 0:
            return ""
        out, i = [], i + 1
        while i < len(self.buf):
            c = self.buf[i]
            if c == '"':
                break
            if c == "\\":
                if i + 1 >= len(self.buf):
                    break
                n = self.buf[i + 1]
                if n == "u":
                    if i + 6 > len(self.buf):
                        break
                    out.append(chr(int(self.buf[i + 2:i + 6], 16)))
                    i += 6
                    continue
                out.append(self._ESC.get(n, n))
                i += 2
                continue
            out.append(c)
            i += 1
        return "".join(out)

    def feed(self, piece: str) -> str:
        self.buf += piece
        text = self._decoded()
        new, self.emitted = text[self.emitted:], len(text)
        return new


class ClaudeRunner:
    """Real runner. `run_json()` = one structured call; `stream()` yields ("delta", text) then ("result", RunResult).
    `calls` counts every process started (retries included); `cost_usd` is the running total of CLI-reported cost."""

    def __init__(self, model: str | None = None, effort: str | None = None, timeout: float = 120.0,
                 sleep: Callable[[float], None] = time.sleep, delta_field: str = "answer"):
        self.model = model or os.environ.get("FOLIO_READER_MODEL", DEFAULT_MODEL)
        self.effort = effort if effort is not None else os.environ.get("FOLIO_READER_EFFORT", "")
        self.timeout, self._sleep, self.delta_field = timeout, sleep, delta_field
        self.cost_usd, self.calls = 0.0, 0

    def _argv(self, system: str, extra: list[str], model: str | None, effort: str | None) -> list[str]:
        model = model or self.model
        if not model.startswith("claude-haiku"):      # user rule: every Claude call is Haiku; no fallback to another model
            raise ValueError(f"only Haiku models may run here, got {model!r}")
        argv = [resolve_claude_binary(), "-p", *extra, "--model", model,
                "--append-system-prompt", system, *BASE_FLAGS]
        eff = self.effort if effort is None else effort
        return argv + (["--effort", eff] if eff else [])

    def _spawn(self, argv: list[str], cwd: str) -> subprocess.Popen:
        self.calls += 1
        return subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", start_new_session=(os.name != "nt"),
            creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0))

    @staticmethod
    def _check_size(prompt: str) -> None:
        if len(prompt.encode("utf-8")) > MAX_STDIN_BYTES:
            raise ValueError("prompt over the stdin cap")

    def run_json(self, prompt: str, system: str, schema: dict, model: str | None = None,
                 effort: str | None = None) -> RunResult:
        self._check_size(prompt)
        argv = self._argv(system, ["--output-format", "json", "--json-schema", json.dumps(schema)], model, effort)
        bad = timeouts = rate = 0
        while True:
            with tempfile.TemporaryDirectory(prefix="folio_claude_") as cwd:
                proc = self._spawn(argv, cwd)
                try:
                    out, err = proc.communicate(input=prompt, timeout=self.timeout)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    timeouts += 1
                    if timeouts <= 1:
                        continue
                    raise ClaudeTimeout(f"claude exceeded {self.timeout}s twice") from None
            try:
                if proc.returncode != 0:
                    raise classify(f"{out}\n{err}", proc.returncode)
                res = parse_json_result(out)
                self.cost_usd += res.cost_usd
                return res
            except BadOutput:
                bad += 1
                if bad > 1:
                    raise
            except RateLimited:
                rate += 1
                if rate > 2:
                    raise
                self._sleep(2 ** rate)

    def stream(self, prompt: str, system: str, schema: dict | None = None, model: str | None = None,
               effort: str | None = None) -> Iterator[tuple[str, object]]:
        """With a schema, deltas are the decoded `delta_field` text of the streaming JSON object and the final
        RunResult carries the full structured output. Not retried once a token was delivered; a rate limit or a
        timeout before the first token is."""
        self._check_size(prompt)
        extra = ["--output-format", "stream-json", "--verbose", "--include-partial-messages"]
        if schema is not None:
            extra += ["--json-schema", json.dumps(schema)]
        argv = self._argv(system, extra, model, effort)
        for attempt in (1, 2, 3):
            started, final = False, None
            streamer = JsonFieldStreamer(self.delta_field)
            with tempfile.TemporaryDirectory(prefix="folio_claude_") as cwd:
                proc = self._spawn(argv, cwd)
                timer = threading.Timer(self.timeout * 2, proc.kill)  # watchdog
                timer.start()
                err_holder: list[str] = []
                threading.Thread(target=lambda: err_holder.append(proc.stderr.read()), daemon=True).start()
                try:
                    proc.stdin.write(prompt)
                    proc.stdin.close()
                    for line in proc.stdout:
                        try:
                            ev = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if ev.get("type") == "stream_event":
                            e = ev.get("event") or {}
                            d = e.get("delta") or {}
                            if e.get("type") != "content_block_delta":
                                continue
                            if d.get("type") == "text_delta":
                                text = d.get("text", "")
                            elif d.get("type") == "input_json_delta":
                                text = streamer.feed(d.get("partial_json", ""))
                            else:
                                text = ""
                            if text:
                                started = True
                                yield "delta", text
                        elif ev.get("type") == "result":
                            final = ev
                    proc.wait()
                finally:
                    timer.cancel()
                    if proc.poll() is None:
                        proc.kill()
            if final is None:
                err_text = "".join(err_holder)
                err = classify(err_text, proc.returncode or 1)
                if type(err) is ClaudeError and not err_text.strip():
                    err = ClaudeTimeout("claude produced no result (killed by the watchdog or crashed)")
                if isinstance(err, (RateLimited, ClaudeTimeout)) and not started and attempt < 3:
                    self._sleep(2 ** attempt)
                    continue
                raise err
            res = to_result(final, want_object=schema is not None)
            self.cost_usd += res.cost_usd
            yield "result", res
            return


class FakeRunner:
    """Scripted runner for tests. `outputs` = structured dicts (or Exceptions) returned in order by run_json and,
    for stream(), the next item is streamed: its `delta_field` text in word deltas, then the RunResult.
    Records every prompt, system text and schema. Never starts a process."""

    def __init__(self, outputs=None, cost_usd: float = 0.0, tokens_in: int = 0, tokens_out: int = 0,
                 delta_field: str = "answer"):
        self.outputs = list(outputs or [])
        self.cost_usd_each, self.tokens_in, self.tokens_out = cost_usd, tokens_in, tokens_out
        self.delta_field = delta_field
        self.prompts: list[str] = []
        self.systems: list[str] = []
        self.schemas: list[dict | None] = []
        self.cost_usd, self.calls = 0.0, 0

    def _next(self, prompt, system, schema):
        self.calls += 1
        self.prompts.append(prompt)
        self.systems.append(system)
        self.schemas.append(schema)
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        self.cost_usd += self.cost_usd_each
        return item

    def _res(self, out: dict) -> RunResult:
        return RunResult(output=out, text=json.dumps(out), cost_usd=self.cost_usd_each,
                         tokens_in=self.tokens_in, tokens_out=self.tokens_out)

    def run_json(self, prompt, system, schema, model=None, effort=None) -> RunResult:
        return self._res(self._next(prompt, system, schema))

    def stream(self, prompt, system, schema=None, model=None, effort=None):
        out = self._next(prompt, system, schema)
        words = str(out.get(self.delta_field, "")).split(" ")
        for i, w in enumerate(words):
            yield "delta", (w if i == 0 else " " + w)
        yield "result", self._res(out)
