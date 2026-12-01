"""HTTP surface of the gateway (FastAPI)."""

from __future__ import annotations

import copy
import hashlib
import hmac
import os
import threading
import time
from typing import Any, Callable

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import tools
from .approvals import ApprovalError, ApprovalStatus, ApprovalStore
from .audit import AuditLog, canonical_digest
from .config import AgentStatus, GatewayConfig, load_config
from .engine import Verdict, evaluate
from .metering import CostMeter, UnknownModelError, Usage

_NO_AGENT_HASH = "0" * 64


class ToolCallRequest(BaseModel):
    tool: str
    arguments: dict[str, Any] = {}
    usage: Usage | None = None


class DecisionRequest(BaseModel):
    approve: bool
    approver: str
    note: str | None = None


class AdminAction(BaseModel):
    actor: str
    note: str | None = None


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization[7:].strip() or None


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_app(
    *,
    config: GatewayConfig,
    audit_path: str,
    admin_token: str | None = None,
    clock: Callable[[], float] = time.time,
) -> FastAPI:
    audit = AuditLog(audit_path)
    meter = CostMeter(config.models)
    approvals = ApprovalStore(config.approval_ttl_seconds)
    statuses: dict[str, AgentStatus] = {a: cfg.status for a, cfg in config.agents.items()}
    status_lock = threading.Lock()
    decision_lock = threading.Lock()

    app = FastAPI(title="Agent Gateway", version="0.1.0")

    # ------------------------------------------------------------------ auth
    def authenticate_agent(authorization: str | None, agent_id: str | None) -> str:
        token = _bearer(authorization)
        agent = config.agents.get(agent_id or "")
        expected = agent.token_sha256 if agent else _NO_AGENT_HASH
        digest_ok = hmac.compare_digest(_sha256(token or ""), expected)
        if agent is None or token is None or not digest_ok:
            audit.append("auth.failed", claimed_agent_id=str(agent_id)[:64])
            raise HTTPException(status_code=401, detail="invalid_credentials")
        return agent_id  # type: ignore[return-value]

    def is_admin(authorization: str | None) -> bool:
        token = _bearer(authorization)
        return bool(admin_token and token and hmac.compare_digest(token, admin_token))

    def require_admin(authorization: str | None) -> None:
        if not admin_token:
            raise HTTPException(status_code=503, detail="admin_api_disabled")
        if not is_admin(authorization):
            audit.append("auth.failed", claimed_agent_id="<admin>")
            raise HTTPException(status_code=401, detail="invalid_credentials")

    def current_status(agent_id: str) -> AgentStatus:
        with status_lock:
            return statuses[agent_id]

    def run_tool(agent_id: str, tool: str, args: dict[str, Any], usage_cost: float,
                 approval_id: str | None = None) -> tuple[dict[str, Any], float]:
        result = tools.execute(tool, args)
        cost = config.tools[tool].cost_usd + usage_cost
        meter.record(agent_id, cost, clock())
        meter.note(agent_id, "executed")
        audit.append(
            "tool_call.executed",
            agent_id=agent_id,
            tool=tool,
            args_digest=canonical_digest(args),
            cost_usd=round(cost, 6),
            approval_id=approval_id,
        )
        return result, cost

    # ----------------------------------------------------------- tool calls
    @app.post("/v1/tool-calls")
    def tool_call(
        body: ToolCallRequest,
        authorization: str | None = Header(default=None),
        x_agent_id: str | None = Header(default=None),
    ):
        agent_id = authenticate_agent(authorization, x_agent_id)
        now = clock()
        digest = canonical_digest(body.arguments)
        decision = evaluate(
            agent=config.agents[agent_id],
            status=current_status(agent_id),
            tool=body.tool,
            tool_cfg=config.tools.get(body.tool),
            spent_usd=meter.spent(agent_id, now),
        )

        if decision.verdict is Verdict.deny:
            meter.note(agent_id, "denied")
            audit.append("tool_call.denied", agent_id=agent_id, tool=body.tool,
                         reason=decision.reason, args_digest=digest)
            return JSONResponse(status_code=403,
                                content={"decision": "denied", "reason": decision.reason})

        try:
            tools.validate(body.tool, body.arguments)
            usage_cost = meter.usage_cost(body.usage)
        except (tools.ToolError, UnknownModelError) as exc:
            audit.append("tool_call.invalid", agent_id=agent_id, tool=body.tool,
                         reason=str(exc), args_digest=digest)
            return JSONResponse(status_code=422,
                                content={"decision": "invalid", "reason": str(exc)})

        if decision.verdict is Verdict.approval:
            approval = approvals.create(
                agent_id=agent_id, tool=body.tool, arguments=body.arguments,
                reason=decision.reason, now=now, usage_cost_usd=usage_cost,
            )
            meter.note(agent_id, "pending_approval")
            audit.append("approval.requested", agent_id=agent_id, tool=body.tool,
                         reason=decision.reason, args_digest=digest, approval_id=approval.id)
            return JSONResponse(status_code=202, content={
                "decision": "approval_required",
                "reason": decision.reason,
                "approval_id": approval.id,
                "expires_at": approval.expires_at,
            })

        result, cost = run_tool(agent_id, body.tool, body.arguments, usage_cost)
        return {"decision": "allowed", "reason": decision.reason,
                "result": result, "cost_usd": round(cost, 6)}

    # ------------------------------------------------------------ approvals
    @app.get("/v1/approvals")
    def list_pending(authorization: str | None = Header(default=None)):
        require_admin(authorization)
        return {"pending": [a.public() for a in approvals.list_pending(clock())]}

    @app.get("/v1/approvals/{approval_id}")
    def get_approval(
        approval_id: str,
        authorization: str | None = Header(default=None),
        x_agent_id: str | None = Header(default=None),
    ):
        admin = is_admin(authorization)
        caller = None if admin else authenticate_agent(authorization, x_agent_id)
        try:
            approval = approvals.get(approval_id, clock())
        except ApprovalError:
            raise HTTPException(status_code=404, detail="unknown_approval")
        if not admin and approval.agent_id != caller:
            raise HTTPException(status_code=404, detail="unknown_approval")
        return approval.public()

    @app.post("/v1/approvals/{approval_id}/decision")
    def decide(
        approval_id: str,
        body: DecisionRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        with decision_lock:
            now = clock()
            try:
                approval = approvals.get(approval_id, now)
            except ApprovalError:
                raise HTTPException(status_code=404, detail="unknown_approval")
            if approval.status is not ApprovalStatus.pending:
                raise HTTPException(status_code=409, detail=f"approval_{approval.status.value}")

            if not body.approve:
                approvals.resolve(approval_id, status=ApprovalStatus.rejected,
                                  decided_by=body.approver, note=body.note, now=now)
                audit.append("approval.rejected", agent_id=approval.agent_id, tool=approval.tool,
                             approval_id=approval_id, approver=body.approver)
                return approval.public()

            # Re-evaluate at execution time: the agent may have been suspended,
            # retired or have exhausted its budget while the request was pending.
            recheck = evaluate(
                agent=config.agents[approval.agent_id],
                status=current_status(approval.agent_id),
                tool=approval.tool,
                tool_cfg=config.tools.get(approval.tool),
                spent_usd=meter.spent(approval.agent_id, now),
            )
            if recheck.verdict is Verdict.deny:
                approvals.resolve(approval_id, status=ApprovalStatus.rejected,
                                  decided_by=body.approver,
                                  note=f"revoked_before_execution:{recheck.reason}", now=now)
                audit.append("approval.revoked", agent_id=approval.agent_id, tool=approval.tool,
                             approval_id=approval_id, approver=body.approver, reason=recheck.reason)
                raise HTTPException(status_code=409, detail=f"revoked_before_execution:{recheck.reason}")

            args = copy.deepcopy(approval.arguments)
            result, _ = run_tool(approval.agent_id, approval.tool, args,
                                 approval.usage_cost_usd, approval_id=approval_id)
            approvals.resolve(approval_id, status=ApprovalStatus.approved,
                              decided_by=body.approver, note=body.note, now=now, result=result)
            audit.append("approval.approved", agent_id=approval.agent_id, tool=approval.tool,
                         approval_id=approval_id, approver=body.approver)
            return approval.public()

    # ------------------------------------------------------ agent lifecycle
    def change_status(agent_id: str, new: AgentStatus, body: AdminAction,
                      authorization: str | None):
        require_admin(authorization)
        if agent_id not in config.agents:
            raise HTTPException(status_code=404, detail="unknown_agent")
        with status_lock:
            old = statuses[agent_id]
            if old is AgentStatus.retired:
                raise HTTPException(status_code=409, detail="agent_retired")
            statuses[agent_id] = new
        audit.append("agent.status_changed", agent_id=agent_id, old=old.value,
                     new=new.value, actor=body.actor, note=body.note)
        return {"agent_id": agent_id, "status": new.value}

    @app.post("/v1/agents/{agent_id}/suspend")
    def suspend(agent_id: str, body: AdminAction, authorization: str | None = Header(default=None)):
        return change_status(agent_id, AgentStatus.suspended, body, authorization)

    @app.post("/v1/agents/{agent_id}/resume")
    def resume(agent_id: str, body: AdminAction, authorization: str | None = Header(default=None)):
        return change_status(agent_id, AgentStatus.active, body, authorization)

    @app.post("/v1/agents/{agent_id}/retire")
    def retire(agent_id: str, body: AdminAction, authorization: str | None = Header(default=None)):
        return change_status(agent_id, AgentStatus.retired, body, authorization)

    @app.get("/v1/agents/{agent_id}/usage")
    def usage(agent_id: str, authorization: str | None = Header(default=None)):
        require_admin(authorization)
        cfg = config.agents.get(agent_id)
        if cfg is None:
            raise HTTPException(status_code=404, detail="unknown_agent")
        return {
            "agent_id": agent_id,
            "owner": cfg.owner,
            "risk": cfg.risk.value,
            "status": current_status(agent_id).value,
            "budget_usd": cfg.monthly_budget_usd,
            **meter.report(agent_id, clock()),
        }

    # ----------------------------------------------------------------- misc
    @app.get("/v1/audit/verify")
    def verify_audit(authorization: str | None = Header(default=None)):
        require_admin(authorization)
        result = audit.verify()
        return {"ok": result.ok, "records": result.records, "first_bad_seq": result.first_bad_seq}

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app


def app_from_env() -> FastAPI:
    """Factory for `uvicorn --factory agent_gateway.app:app_from_env`."""
    config = load_config(os.environ.get("AGENT_GATEWAY_CONFIG", "config/policy.example.yaml"))
    return create_app(
        config=config,
        audit_path=os.environ.get("AGENT_GATEWAY_AUDIT", "audit.jsonl"),
        admin_token=os.environ.get("AGENT_GATEWAY_ADMIN_TOKEN"),
    )
