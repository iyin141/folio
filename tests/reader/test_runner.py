import json

import pytest

from folio.reader.claude_headless import BadOutput, FakeRunner, JsonFieldStreamer, RateLimited, make_json_runnable
from folio.reader.claude_headless.errors import AuthExpired, classify
from folio.reader.claude_headless.runner import ClaudeRunner, parse_json_result, resolve_claude_binary


def test_resolve_binary():
    assert resolve_claude_binary({"CLAUDE_BINARY": "/x/claude"}, which=lambda n: None) == "/x/claude"
    assert resolve_claude_binary({}, which=lambda n: None) == "claude"
    assert resolve_claude_binary({}, which=lambda n: "/usr/bin/claude").endswith("claude")


def test_resolve_windows_shim(tmp_path, monkeypatch):
    monkeypatch.setattr("os.name", "nt")
    real = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    real.parent.mkdir(parents=True)
    real.write_text("")
    assert resolve_claude_binary({}, which=lambda n: str(tmp_path / "claude")) == str(real)


def test_parse_result_cost_and_tokens():
    out = json.dumps({"structured_output": {"answer": "x"}, "total_cost_usd": 0.01, "is_error": False,
                      "usage": {"input_tokens": 2, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 10,
                                "output_tokens": 7}})
    r = parse_json_result(out)
    assert r.output == {"answer": "x"} and r.cost_usd == 0.01 and (r.tokens_in, r.tokens_out) == (112, 7)


def test_parse_result_errors():
    with pytest.raises(BadOutput):
        parse_json_result("not json")
    with pytest.raises(BadOutput):
        parse_json_result(json.dumps({"result": "plain text"}))
    with pytest.raises(RateLimited):
        parse_json_result(json.dumps({"is_error": True, "result": "usage limit reached"}))
    assert isinstance(classify("Not logged in"), AuthExpired)


def test_json_field_streamer_handles_split_escapes():
    s = JsonFieldStreamer()
    pieces = ['{"answer": "He said \\"hi', '\\" and \\', 'n left \\u00', 'e9.", "type": "answer"}']
    assert "".join(s.feed(p) for p in pieces) == 'He said "hi" and \n left é.'


class _Proc:
    def __init__(self, rc, out, err=""):
        self.returncode, self._o, self._e = rc, out, err

    def communicate(self, input=None, timeout=None):
        return self._o, self._e


GOOD = json.dumps({"structured_output": {"answer": "ok"}, "total_cost_usd": 0.5})


def _runner(monkeypatch, seq, sleeps=None):
    r = ClaudeRunner(sleep=(sleeps.append if sleeps is not None else (lambda s: None)))
    monkeypatch.setattr(r, "_spawn", lambda argv, cwd: seq.pop(0))
    return r


def test_bad_json_retried_once(monkeypatch):
    assert _runner(monkeypatch, [_Proc(0, "garbage"), _Proc(0, GOOD)]).run_json("p", "s", {}).output == {"answer": "ok"}
    with pytest.raises(BadOutput):
        _runner(monkeypatch, [_Proc(0, "x"), _Proc(0, "y"), _Proc(0, GOOD)]).run_json("p", "s", {})


def test_rate_limit_backoff_then_gives_up(monkeypatch):
    sleeps = []
    rl = _Proc(1, "", "429 rate limit")
    assert _runner(monkeypatch, [rl, rl, _Proc(0, GOOD)], sleeps).run_json("p", "s", {}).cost_usd == 0.5
    assert sleeps == [2, 4]
    with pytest.raises(RateLimited):
        _runner(monkeypatch, [rl, rl, rl, _Proc(0, GOOD)]).run_json("p", "s", {})


def test_auth_expired_never_retried(monkeypatch):
    seq = [_Proc(1, "", "Not logged in"), _Proc(0, GOOD)]
    with pytest.raises(AuthExpired):
        _runner(monkeypatch, seq).run_json("p", "s", {})
    assert len(seq) == 1


def test_argv_flags():
    argv = ClaudeRunner(model="claude-haiku-5-5", effort="low")._argv("SYS", ["--output-format", "json"], None, None)
    for flag in ("-p", "--tools", "--no-session-persistence", "--disable-slash-commands", "--safe-mode", "--effort"):
        assert flag in argv
    assert "--bare" not in argv and argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert argv[argv.index("--tools") + 1] == ""


def test_fake_runner_and_langchain_adapter():
    fr = FakeRunner([{"answer": "a b c"}, {"answer": "d"}], cost_usd=0.1, tokens_in=5, tokens_out=2)
    assert make_json_runnable(fr, "sys", {"type": "object"}).invoke("hello") == {"answer": "a b c"}
    kinds = list(fr.stream("p", "s"))
    assert [k for k, _ in kinds] == ["delta", "result"] and fr.calls == 2 and fr.prompts == ["hello", "p"]


def test_only_haiku_models_run(monkeypatch):
    import pytest
    r = ClaudeRunner(model="claude-haiku-5-5")
    assert "claude-haiku-5-5" in r._argv("s", [], None, None)
    for bad in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"):
        with pytest.raises(ValueError):
            r._argv("s", [], bad, None)
    monkeypatch.setenv("FOLIO_READER_MODEL", "claude-opus-5-5")
    with pytest.raises(ValueError):
        ClaudeRunner()._argv("s", [], None, None)
