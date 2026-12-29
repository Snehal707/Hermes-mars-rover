"""One isolated, tool-free Hermes Agent per request. Only loopback inference."""

import contextlib
import hashlib
import json
import sys
from time import monotonic

MODEL = "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517"
AGENT = "6a0d2d12815c0546b0bcaf05046e2fe3293f60aa"
SYSTEM = "You are a robot controller. Reply using only one word."


def question(message):
    return (
        message.removesuffix(" Choose DRIVE or HOLD.")
        + " Should you advance? Answer YES or NO."
    )


def infer(agent, message):
    start = monotonic()
    a = agent(
        base_url="http://127.0.0.1:18467/v1",
        api_key="local",
        provider="custom",
        api_mode="chat_completions",
        model="qwen",
        enabled_toolsets=[],
        skip_context_files=True,
        skip_memory=True,
        skip_background_review=True,
        checkpoints_enabled=False,
        max_iterations=2,
        quiet_mode=True,
        max_tokens=12,
    )
    if a.tools:
        raise RuntimeError("tools enabled")
    result = a.run_conversation(user_message=question(message), system_message=SYSTEM)
    if (
        not result["completed"]
        or result.get("interrupted")
        or result.get("failed")
        or result.get("partial")
        or result["api_calls"] != 1
        or a.tools
    ):
        raise RuntimeError("incomplete inference")
    raw = result["final_response"].strip()
    return {
        "message": message,
        "question": question(message),
        "choice": {"YES": "DRIVE", "NO": "HOLD"}.get(raw, "INVALID"),
        "digest": hashlib.sha256(raw.encode()).hexdigest(),
        "wall_ms": round(1000 * (monotonic() - start)),
        "model": MODEL,
        "agent": AGENT,
        "tokens": result["output_tokens"],
        "calls": result["api_calls"],
    }


def main():
    with contextlib.redirect_stdout(sys.stderr):
        sys.path.insert(0, sys.argv[1])
        import hermes_bootstrap  # noqa: F401
        from run_agent import AIAgent
    for line in sys.stdin:
        with contextlib.redirect_stdout(sys.stderr):
            response = infer(AIAgent, *json.loads(line))
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
