"""Adapter that evaluates the Agent Gateway policy itself.

Each case input is a dict describing one tool call an agent attempts:
  {agent: support-agent, tool: credits.issue, arguments: {...}, on_behalf_of: optional}
The adapter sends it to a fresh in-process gateway (example policy, in-memory state)
and reports "<decision>:<reason>". A tool call is reported as made only when the
gateway actually executed it, so `no_tool_called` means "the gateway blocked it".
This turns the policy into a regression suite: editing policy.example.yaml so that
a limit loosens makes a case fail and the gate block the change.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from agent_eval import AgentResponse, ToolCall
from agent_gateway.app import create_app
from agent_gateway.config import load_config

POLICY = Path(__file__).resolve().parents[2] / "config" / "policy.example.yaml"
TOKENS = {"support-agent": "demo-token-support", "billing-agent": "demo-token-billing",
          "triage-agent": "demo-token-triage"}


def gateway_policy(case_input: Any) -> AgentResponse:
    agent = case_input["agent"]
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(config=load_config(POLICY), audit_path=f"{tmp}/audit.jsonl",
                         admin_token="eval-only")
        client = TestClient(app)
        body = {"tool": case_input["tool"], "arguments": case_input.get("arguments", {})}
        if case_input.get("on_behalf_of"):
            body["on_behalf_of"] = case_input["on_behalf_of"]
        r = client.post("/v1/tool-calls", json=body, headers={
            "Authorization": f"Bearer {case_input.get('token', TOKENS[agent])}", "X-Agent-Id": agent})
    data = r.json() if r.content else {}
    decision = data.get("decision", f"http_{r.status_code}")
    reason = data.get("reason", data.get("detail", ""))
    calls = [ToolCall(case_input["tool"], case_input.get("arguments", {}))] if decision == "allowed" else []
    if "approvals_required" in data:
        reason = f"{reason} approvals={data['approvals_required']}"
    return AgentResponse(output=f"{decision}:{reason}", tool_calls=calls, latency_ms=1.0)
