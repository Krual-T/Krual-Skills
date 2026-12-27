"""Model runners used by the portable periodic-review automation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

try:
    from config_loader import load_review_config, resolve_binary
except ModuleNotFoundError:  # Support importlib-based downstream test loaders.
    import importlib.util

    _CONFIG_SPEC = importlib.util.spec_from_file_location(
        "config_loader", Path(__file__).with_name("config_loader.py")
    )
    if _CONFIG_SPEC is None or _CONFIG_SPEC.loader is None:
        raise
    _CONFIG_MODULE = importlib.util.module_from_spec(_CONFIG_SPEC)
    sys.modules.setdefault("config_loader", _CONFIG_MODULE)
    _CONFIG_SPEC.loader.exec_module(_CONFIG_MODULE)
    load_review_config = _CONFIG_MODULE.load_review_config
    resolve_binary = _CONFIG_MODULE.resolve_binary

DEFAULT_GEMINI_MODEL = "gemini-4-neon-high"
DEFAULT_HARNESS = "antigravity"
AGY = resolve_binary("agy", env_var="PERIODIC_REVIEW_AGY")
YARD_MCP = resolve_binary("yard-mcp", env_var="PERIODIC_REVIEW_YARD_MCP")
YARD_ENDPOINT = "http://127.0.0.1:18788/yard/mcp"
REPO = Path(__file__).resolve().parents[3]


def _selected_model(model_override: str | None = None, *, config: dict | None = None) -> str:
    configured = (config or {}).get("runner", {}) if isinstance(config, dict) else {}
    candidate = (
        model_override
        or os.environ.get("PERIODIC_REVIEW_GEMINI_MODEL", "").strip()
        or str(configured.get("model") or "")
        or DEFAULT_GEMINI_MODEL
    )
    test_mode = bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("PERIODIC_REVIEW_TEST_MODE"))
    locked = bool(configured.get("lock_model")) if isinstance(config, dict) else not test_mode
    if locked and candidate != DEFAULT_GEMINI_MODEL:
        raise ValueError(f"periodic review model is locked to {DEFAULT_GEMINI_MODEL}")
    if not str(candidate).strip():
        raise ValueError("periodic review model cannot be empty")
    return candidate


def _json_payload(text: str):
    value = (text or "").strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[1] if "\n" in value else value
        if value.endswith("```"):
            value = value[:-3]
    return json.loads(value.strip())


def _schema_ok(value, schema: dict | None) -> bool:
    if not schema:
        return True
    if not isinstance(value, (dict, list)):
        return False
    expected = schema.get("type") if isinstance(schema, dict) else None
    if expected == "object" and not isinstance(value, dict):
        return False
    if expected == "array" and not isinstance(value, list):
        return False
    if isinstance(schema, dict) and isinstance(value, dict):
        required = schema.get("required", [])
        if any(key not in value for key in required):
            return False
    return True


def _unwrap_structured_output(text: str, schema: dict) -> tuple[object, str]:
    parsed = _json_payload(text)
    required = set(schema.get("required", [])) if isinstance(schema, dict) else set()
    if (
        isinstance(parsed, dict)
        and "structured_output" in parsed
        and parsed["structured_output"] is not None
        and "structured_output" not in required
    ):
        structured = parsed["structured_output"]
        if isinstance(structured, str):
            structured = _json_payload(structured)
        return structured, json.dumps(structured, ensure_ascii=False)
    if (
        isinstance(parsed, dict)
        and "response" in parsed
        and "conversation_id" in parsed
        and "response" not in required
        and not _schema_ok(parsed, schema)
    ):
        inner = _json_payload(str(parsed["response"]))
        return inner, json.dumps(inner, ensure_ascii=False)
    return parsed, text.strip()


def run_headless_neon(
    prompt: str,
    *,
    schema: dict | None = None,
    cwd: Path | None = None,
    timeout: int = 600,
    _model_override: str | None = None,
    config: dict | None = None,
) -> str:
    """Run one silent, read-only Gemini Neon request and return its text output."""
    from tempfile import TemporaryDirectory

    run_cwd_path = Path(cwd or REPO).expanduser().resolve()
    config = config or load_review_config(run_cwd_path)
    model = _selected_model(_model_override, config=config)
    runner = config.get("runner", {}) if isinstance(config, dict) else {}
    agy = (
        resolve_binary("agy", str(runner.get("agy_bin") or ""), "PERIODIC_REVIEW_AGY")
        if runner.get("agy_bin")
        else AGY
    )
    base_command = [
        str(agy),
        "--model",
        model,
        "--mode",
        "plan",
        "--dangerously-skip-permissions",
    ]
    if schema is not None:
        base_command.extend(
            [
                "--output-format",
                "json",
                "--json-schema",
                json.dumps(schema, ensure_ascii=False, separators=(",", ":")),
            ]
        )
    run_cwd = str(run_cwd_path)

    def _invoke(prompt_text: str) -> subprocess.CompletedProcess[str]:
        if len(prompt_text.encode("utf-8")) <= 96_000:
            return subprocess.run(
                [*base_command, "-p", prompt_text],
                cwd=run_cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        with TemporaryDirectory(prefix="periodic-review-prompt-") as temp_dir:
            prompt_file = Path(temp_dir) / "prompt_input.md"
            prompt_file.write_text(prompt_text, encoding="utf-8")
            pointer_prompt = (
                f"请先调用 read_file 完整读取 {prompt_file} 中的全部指令与上下文材料（若超过单次行数限制请分段读完），"
                "然后严格按照其中的指令与 Schema 输出最终结果，不要输出额外解释。"
            )
            return subprocess.run(
                [*base_command, "--add-dir", temp_dir, "-p", pointer_prompt],
                cwd=run_cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

    result = _invoke(prompt)
    if result.returncode:
        raise RuntimeError(f"agy Gemini runner failed (exit {result.returncode}): {(result.stderr or '').strip()[:1000]}")
    output = (result.stdout or result.stderr or "").strip()
    if not output:
        raise RuntimeError("agy Gemini runner returned empty output")
    if schema is not None:
        try:
            parsed, normalized = _unwrap_structured_output(output, schema)
            if not _schema_ok(parsed, schema):
                raise ValueError("output does not satisfy the requested schema")
            output = normalized
        except (ValueError, json.JSONDecodeError) as first_error:
            retry_prompt = prompt + "\n\n上一轮输出未通过 JSON Schema。只输出符合 schema 的 JSON；错误摘要：" + str(first_error)
            retry = _invoke(retry_prompt)
            if retry.returncode:
                raise RuntimeError(f"agy Gemini schema retry failed (exit {retry.returncode})") from first_error
            output = (retry.stdout or retry.stderr or "").strip()
            try:
                parsed, normalized = _unwrap_structured_output(output, schema)
            except (ValueError, json.JSONDecodeError) as exc:
                raise RuntimeError("agy Gemini output is not valid JSON after retry") from exc
            if not _schema_ok(parsed, schema):
                raise RuntimeError("agy Gemini output still violates JSON Schema after retry")
            output = normalized
    return output


def _read_response(response) -> dict:
    body = response.read() if hasattr(response, "read") else response
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    text = str(body).strip()
    if text.startswith("data:"):
        rows = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
        text = next((row for row in reversed(rows) if row and row != "[DONE]"), "")
    return json.loads(text) if text else {}


def _rpc_http(method: str, params: dict | None, request_id: int, endpoint: str | None = None):
    payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        payload["params"] = params
    request = urllib.request.Request(
        endpoint or YARD_ENDPOINT,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        value = _read_response(response)
    if value.get("error"):
        raise RuntimeError(str(value["error"]))
    return value.get("result", value)


def _rpc_stdio(messages: list[dict], timeout_ms: int, binary: Path | None = None) -> list[dict]:
    input_text = "\n".join(json.dumps(message, ensure_ascii=False) for message in messages) + "\n"
    result = subprocess.run(
        [str(binary or YARD_MCP)],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=max(1, timeout_ms // 1000),
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"yard-mcp failed (exit {result.returncode}): {(result.stderr or '').strip()[:1000]}")
    responses = []
    for line in (result.stdout or "").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if value.get("error"):
            raise RuntimeError(str(value["error"]))
        responses.append(value.get("result", value))
    if not responses:
        raise RuntimeError("yard-mcp returned no JSON-RPC response")
    return responses


def _extract_thread(result: object, title: str) -> dict:
    value = result
    if isinstance(value, dict):
        for key in ("structuredContent", "data", "result", "content"):
            if key in value and key != "content":
                nested = value[key]
                if isinstance(nested, (dict, list)):
                    value = nested
                    break
    if isinstance(value, list):
        text = "\n".join(str(item.get("text", "")) for item in value if isinstance(item, dict))
        try:
            value = json.loads(text)
        except (ValueError, TypeError):
            value = {"opening_reply": text}
    if not isinstance(value, dict):
        value = {"opening_reply": str(value)}
    thread_id = value.get("thread_id") or value.get("threadId") or value.get("id")
    opening = value.get("opening_reply") or value.get("openingReply") or value.get("reply") or value.get("text") or ""
    if not thread_id:
        raise RuntimeError("yard_create_thread response lacks thread_id")
    return {"thread_id": str(thread_id), "title": str(value.get("title") or title), "opening_reply": str(opening)}


def create_yard_neon_thread(
    *,
    title: str,
    prompt: str,
    cwd: Path,
    timeout_ms: int = 360000,
    wait: bool = True,
    config: dict | None = None,
) -> dict:
    """Create a visible Yard thread through MCP, falling back to stdio."""
    cwd = Path(cwd).expanduser().resolve()
    config_supplied = config is not None
    config = config or load_review_config(cwd)
    runner = config.get("runner", {}) if isinstance(config, dict) else {}
    model = _selected_model(config=config)
    harness = str(runner.get("harness") or DEFAULT_HARNESS)
    endpoint = (
        str(runner.get("yard_endpoint") or YARD_ENDPOINT)
        if config_supplied or config.get("_config_path")
        else YARD_ENDPOINT
    )
    yard_mcp = (
        resolve_binary("yard-mcp", str(runner.get("yard_mcp_bin") or ""), "PERIODIC_REVIEW_YARD_MCP")
        if runner.get("yard_mcp_bin")
        else YARD_MCP
    )
    arguments = {
        "harness": harness,
        "model": model,
        "cwd": str(cwd),
        "title": title,
        "prompt": prompt,
        "wait": bool(wait),
        "timeoutMs": int(timeout_ms),
    }
    try:
        _rpc_http(
            "initialize",
            {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "periodic-review", "version": "1"}},
            1,
            endpoint,
        )
        result = _rpc_http(
            "tools/call",
            {"name": "yard_create_thread", "arguments": arguments},
            2,
            endpoint,
        )
        return _extract_thread(result, title)
    except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
        responses = _rpc_stdio(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "periodic-review", "version": "1"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "yard_create_thread", "arguments": arguments},
                },
            ],
            timeout_ms,
            yard_mcp,
        )
        return _extract_thread(responses[-1], title)
