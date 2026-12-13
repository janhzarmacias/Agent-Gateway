"""HTTP surface of the gateway (FastAPI)."""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import math
import os
import threading
import time
from typing import Any, Callable

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

from . import tools
from .approvals import ApprovalError, ApprovalStatus, ApprovalStore
from .audit import AuditLog, canonical_digest
from .auth import ADMIN, APPROVER, AUDITOR, OPERATOR, AuthError, OidcVerifier, Principal
from .config import AgentStatus, GatewayConfig, load_config
from .db import Database
from .delegation import Delegation, DelegationError, DelegationVerifier
from .engine import Verdict, evaluate
from .metering import CostMeter, UnknownModelError, Usage, period_key
from .ratelimit import RateLimiter

_NO_AGENT_HASH = "0" * 64


class ToolCallRequest(BaseModel):
    tool: str
    arguments: dict[str, Any] = {}
    usage: Usage | None = None
    on_behalf_of: str | None = None  # user context for delegated actions


class DecisionRequest(BaseModel):
    approve: bool
    approver: str | None = None  # label only; honoured when the caller is not a verified identity
    note: str | None = None


class AdminAction(BaseModel):
    actor: str | None = None  # label only; honoured when the caller is not a verified identity
    note: str | None = None


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization[7:].strip() or None


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _esc(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def create_app(
    *,
    config: GatewayConfig,
    audit_path: str,
    db_path: str = ":memory:",
    admin_token: str | None = None,
    verifier: OidcVerifier | None = None,
    clock: Callable[[], float] = time.time,
    delegation: DelegationVerifier | None = None,
) -> FastAPI:
    audit = AuditLog(audit_path)
    db = Database(db_path)
    meter = CostMeter(config.models, db)
    approvals = ApprovalStore(config.approval_ttl_seconds, db)
    limiter = RateLimiter(clock)
    decision_lock = threading.Lock()
    status_lock = threading.Lock()

    app = FastAPI(title="Agent Gateway", version="0.2.0")

    # ------------------------------------------------------------------ agents
    def authenticate_agent(authorization: str | None, agent_id: str | None) -> str:
        token = _bearer(authorization)
        agent = config.agents.get(agent_id or "")
        digests = agent.digests if agent else [_NO_AGENT_HASH]
        presented = _sha256(token or "")
        matched = [hmac.compare_digest(presented, d) for d in digests]  # no early exit
        if agent is None or token is None or not any(matched):
            audit.append("auth.failed", claimed_agent_id=str(agent_id)[:64])
            raise HTTPException(status_code=401, detail="invalid_credentials")
        return agent_id  # type: ignore[return-value]

    def authenticate_call(authorization: str | None, agent_id: str | None) -> tuple[str, Delegation | None]:
        token = _bearer(authorization) or ""
        agent = config.agents.get(agent_id or "")
        if delegation is not None and agent is not None and agent.delegation_actor and token.count(".") == 2:
            try:
                grant = delegation.verify(token)
                if grant.chain[-1] != agent.delegation_actor:
                    raise DelegationError("wrong_actor")
            except DelegationError as exc:
                audit.append("auth.failed", claimed_agent_id=str(agent_id)[:64], reason=str(exc))
                raise HTTPException(status_code=401, detail="invalid_credentials")
            return agent_id, grant  # type: ignore[return-value]
        if agent is not None and agent.require_delegated_token:
            audit.append("auth.failed", claimed_agent_id=str(agent_id)[:64], reason="delegated_token_required")
            raise HTTPException(status_code=401, detail="invalid_credentials")
        return authenticate_agent(authorization, agent_id), None

    def status_of(agent_id: str) -> AgentStatus:
        stored = db.get_status(agent_id)
        return AgentStatus(stored) if stored else config.agents[agent_id].status

    # ------------------------------------------------------------------ humans
    def resolve_human(authorization: str | None) -> Principal | None:
        token = _bearer(authorization)
        if not token:
            return None
        if admin_token and hmac.compare_digest(token, admin_token):
            return Principal("admin-token", frozenset({ADMIN}), verified=False)
        if verifier is not None:
            try:
                return verifier.verify(token)
            except AuthError:
                return None
        return None

    def require_human(authorization: str | None, roles: set[str]) -> Principal:
        if not admin_token and verifier is None:
            raise HTTPException(status_code=503, detail="admin_api_disabled")
        principal = resolve_human(authorization)
        if principal is None:
            audit.append("auth.failed", claimed_agent_id="<human>")
            raise HTTPException(status_code=401, detail="invalid_credentials")
        if not principal.has_any(roles):
            audit.append("auth.forbidden", principal=principal.id, needed=sorted(roles))
            raise HTTPException(status_code=403, detail="insufficient_role")
        return principal

    def identity(principal: Principal, label: str | None) -> str:
        """Verified identities are used as proven; a legacy token can only add a label."""
        if principal.verified or not label:
            return principal.id
        return f"{principal.id}:{label}"

    # ----------------------------------------------------------------- helpers
    def run_tool(agent_id: str, tool: str, args: dict[str, Any], usage_cost: float,
                 on_behalf_of: str | None, approval_id: str | None = None) -> tuple[dict[str, Any], float]:
        result = tools.execute(tool, args)
        cost = config.tools[tool].cost_usd + usage_cost
        meter.record_executed(agent_id, cost, clock())
        audit.append(
            "tool_call.executed",
            agent_id=agent_id,
            tool=tool,
            args_digest=canonical_digest(args),
            cost_usd=round(cost, 6),
            on_behalf_of=on_behalf_of,
            approval_id=approval_id,
        )
        return result, cost

    # -------------------------------------------------------------- tool calls
    @app.post("/v1/tool-calls")
    def tool_call(
        body: ToolCallRequest,
        authorization: str | None = Header(default=None),
        x_agent_id: str | None = Header(default=None),
        traceparent: str | None = Header(default=None),
    ):
        agent_id, grant = authenticate_call(authorization, x_agent_id)
        trace_id = traceparent.split("-")[1] if traceparent and traceparent.count("-") == 3 else None
        chain = None
        if grant is not None:
            tool_cfg = config.tools.get(body.tool)
            refusal = grant.refusal(tool_cfg.required_scope if tool_cfg else None, body.arguments)
            if body.on_behalf_of not in (None, grant.subject):
                refusal = "delegation_subject_mismatch"
            chain = [grant.subject, *grant.chain]
            if refusal:
                meter.note(agent_id, "denied")
                audit.append("tool_call.denied", agent_id=agent_id, tool=body.tool, reason=refusal,
                             args_digest=canonical_digest(body.arguments), on_behalf_of=grant.subject,
                             delegation_chain=chain, trace_id=trace_id)
                return JSONResponse(status_code=403, content={"decision": "denied", "reason": refusal})
            body = body.model_copy(update={"on_behalf_of": grant.subject})
            audit.append("delegation.accepted", agent_id=agent_id, tool=body.tool,
                         delegation_chain=chain, trace_id=trace_id)

        key = body.arguments.get("operation_key")
        if not isinstance(key, str) or not key:
            return handle_call(agent_id, body)

        digest = canonical_digest(body.arguments)
        stored = db.reserve_key(agent_id, key, digest)
        if stored is not None:
            if stored["args_digest"] != digest:
                return JSONResponse(status_code=409, content={"decision": "denied", "reason": "idempotency_conflict"})
            if stored["status_code"] is None:
                return JSONResponse(status_code=409, content={"decision": "denied", "reason": "idempotency_in_progress"})
            audit.append("tool_call.replayed", agent_id=agent_id, tool=body.tool, args_digest=digest)
            return JSONResponse(status_code=stored["status_code"], content=json.loads(stored["body"]),
                                headers={"Idempotent-Replay": "true"})
        response = handle_call(agent_id, body)
        if isinstance(response, JSONResponse):
            db.settle_key(agent_id, key, response.status_code, json.loads(response.body))
        else:
            db.settle_key(agent_id, key, 200, response)
        return response

    def handle_call(agent_id: str, body: ToolCallRequest):
        agent_cfg = config.agents[agent_id]
        now = clock()
        digest = canonical_digest(body.arguments)

        allowed, retry_after = limiter.allow(agent_id, agent_cfg.rate_limit_per_minute)
        if not allowed:
            meter.note(agent_id, "rate_limited")  # counted, not audited, to avoid log flooding
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
                content={"decision": "denied", "reason": "rate_limited"},
            )

        decision = evaluate(
            agent=agent_cfg,
            status=status_of(agent_id),
            tool=body.tool,
            tool_cfg=config.tools.get(body.tool),
            spent_usd=meter.spent(agent_id, now),
            arguments=body.arguments,
            on_behalf_of=body.on_behalf_of,
        )

        if decision.verdict is Verdict.deny:
            meter.note(agent_id, "denied")
            audit.append("tool_call.denied", agent_id=agent_id, tool=body.tool,
                         reason=decision.reason, args_digest=digest, on_behalf_of=body.on_behalf_of)
            return JSONResponse(status_code=403,
                                content={"decision": "denied", "reason": decision.reason})

        try:
            tools.validate(body.tool, body.arguments)
            usage_cost = meter.usage_cost(body.usage)
        except (tools.ToolError, UnknownModelError) as exc:
            meter.note(agent_id, "invalid")
            audit.append("tool_call.invalid", agent_id=agent_id, tool=body.tool,
                         reason=str(exc), args_digest=digest)
            return JSONResponse(status_code=422,
                                content={"decision": "invalid", "reason": str(exc)})

        if decision.verdict is Verdict.approval:
            approval = approvals.create(
                agent_id=agent_id, tool=body.tool, arguments=body.arguments,
                reason=decision.reason, now=now, required=decision.approvals,
                on_behalf_of=body.on_behalf_of, usage_cost_usd=usage_cost,
            )
            meter.note(agent_id, "pending_approval")
            audit.append("approval.requested", agent_id=agent_id, tool=body.tool,
                         reason=decision.reason, args_digest=digest, approval_id=approval.id,
                         approvals_required=decision.approvals, on_behalf_of=body.on_behalf_of)
            return JSONResponse(status_code=202, content={
                "decision": "approval_required",
                "reason": decision.reason,
                "approval_id": approval.id,
                "approvals_required": approval.required,
                "expires_at": approval.expires_at,
            })

        result, cost = run_tool(agent_id, body.tool, body.arguments, usage_cost, body.on_behalf_of)
        return {"decision": "allowed", "reason": decision.reason,
                "result": result, "cost_usd": round(cost, 6)}

    # --------------------------------------------------------------- approvals
    @app.get("/v1/approvals")
    def list_pending(authorization: str | None = Header(default=None)):
        require_human(authorization, {APPROVER, AUDITOR, OPERATOR})
        return {"pending": [a.public() for a in approvals.list_pending(clock())]}

    @app.get("/v1/approvals/{approval_id}")
    def get_approval(
        approval_id: str,
        authorization: str | None = Header(default=None),
        x_agent_id: str | None = Header(default=None),
    ):
        human = resolve_human(authorization)
        privileged = human is not None and human.has_any({APPROVER, AUDITOR, OPERATOR})
        caller = None if privileged else authenticate_agent(authorization, x_agent_id)
        try:
            approval = approvals.get(approval_id, clock())
        except ApprovalError:
            raise HTTPException(status_code=404, detail="unknown_approval")
        if not privileged and approval.agent_id != caller:
            raise HTTPException(status_code=404, detail="unknown_approval")
        return approval.public()

    @app.post("/v1/approvals/{approval_id}/decision")
    def decide(
        approval_id: str,
        body: DecisionRequest,
        authorization: str | None = Header(default=None),
    ):
        principal = require_human(authorization, {APPROVER})
        approver = identity(principal, body.approver)
        with decision_lock:
            now = clock()
            try:
                approval = approvals.get(approval_id, now)
            except ApprovalError:
                raise HTTPException(status_code=404, detail="unknown_approval")
            if approval.status is not ApprovalStatus.pending:
                raise HTTPException(status_code=409, detail=f"approval_{approval.status.value}")

            if approval.on_behalf_of and approval.on_behalf_of == principal.id:
                audit.append("approval.refused", approval_id=approval_id, approver=approver,
                             reason="segregation_of_duties")
                raise HTTPException(status_code=403, detail="segregation_of_duties")

            if not body.approve:
                approval = approvals.resolve(approval_id, status=ApprovalStatus.rejected,
                                             decided_by=approver, note=body.note, now=now)
                audit.append("approval.rejected", agent_id=approval.agent_id, tool=approval.tool,
                             approval_id=approval_id, approver=approver)
                return approval.public()

            if approval.required > 1 and not principal.verified:
                raise HTTPException(status_code=403, detail="verified_identity_required")

            # Re-evaluate at execution time: the agent may have been suspended,
            # retired or have exhausted its budget while the request was pending.
            recheck = evaluate(
                agent=config.agents[approval.agent_id],
                status=status_of(approval.agent_id),
                tool=approval.tool,
                tool_cfg=config.tools.get(approval.tool),
                spent_usd=meter.spent(approval.agent_id, now),
                arguments=approval.arguments,
                on_behalf_of=approval.on_behalf_of,
            )
            if recheck.verdict is Verdict.deny:
                approvals.resolve(approval_id, status=ApprovalStatus.rejected, decided_by=approver,
                                  note=f"revoked_before_execution:{recheck.reason}", now=now)
                audit.append("approval.revoked", agent_id=approval.agent_id, tool=approval.tool,
                             approval_id=approval_id, approver=approver, reason=recheck.reason)
                raise HTTPException(status_code=409, detail=f"revoked_before_execution:{recheck.reason}")

            try:
                approval = approvals.add_vote(approval_id, approver, body.note, now)
            except ApprovalError as exc:
                raise HTTPException(status_code=409, detail=str(exc))
            audit.append("approval.vote", agent_id=approval.agent_id, tool=approval.tool,
                         approval_id=approval_id, approver=approver,
                         received=len(approval.approvers), required=approval.required)

            if len(approval.approvers) < approval.required:
                return approval.public()

            args = copy.deepcopy(approval.arguments)
            result, _ = run_tool(approval.agent_id, approval.tool, args, approval.usage_cost_usd,
                                 approval.on_behalf_of, approval_id=approval_id)
            approval = approvals.resolve(approval_id, status=ApprovalStatus.approved,
                                         decided_by=approver, note=body.note, now=now, result=result)
            audit.append("approval.approved", agent_id=approval.agent_id, tool=approval.tool,
                         approval_id=approval_id, approvers=approval.approvers)
            return approval.public()

    # --------------------------------------------------------- agent lifecycle
    def change_status(agent_id: str, new: AgentStatus, body: AdminAction, authorization: str | None):
        principal = require_human(authorization, {OPERATOR})
        if agent_id not in config.agents:
            raise HTTPException(status_code=404, detail="unknown_agent")
        with status_lock:
            old = status_of(agent_id)
            if old is AgentStatus.retired:
                raise HTTPException(status_code=409, detail="agent_retired")
            db.set_status(agent_id, new.value, clock())
        audit.append("agent.status_changed", agent_id=agent_id, old=old.value, new=new.value,
                     actor=identity(principal, body.actor), note=body.note)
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
        require_human(authorization, {OPERATOR, AUDITOR})
        cfg = config.agents.get(agent_id)
        if cfg is None:
            raise HTTPException(status_code=404, detail="unknown_agent")
        return {
            "agent_id": agent_id,
            "owner": cfg.owner,
            "risk": cfg.risk.value,
            "autonomy": cfg.autonomy.value,
            "status": status_of(agent_id).value,
            "budget_usd": cfg.monthly_budget_usd,
            **meter.report(agent_id, clock()),
        }

    # ------------------------------------------------------ audit and metrics
    @app.get("/v1/audit/verify")
    def verify_audit(authorization: str | None = Header(default=None)):
        require_human(authorization, {AUDITOR, OPERATOR})
        result = audit.verify()
        return {"ok": result.ok, "records": result.records, "first_bad_seq": result.first_bad_seq}

    @app.get("/v1/audit/head")
    def audit_head(authorization: str | None = Header(default=None)):
        """Current chain head. Publish it somewhere the gateway cannot rewrite (see adr/0003)."""
        require_human(authorization, {AUDITOR, OPERATOR})
        seq, head = audit.head()
        return {"seq": seq, "hash": head}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics(authorization: str | None = Header(default=None)):
        require_human(authorization, {AUDITOR, OPERATOR})
        now = clock()
        out: list[str] = []

        out += ["# HELP gateway_tool_calls_total Tool calls by agent and outcome.",
                "# TYPE gateway_tool_calls_total counter"]
        for agent, outcomes in sorted(meter.all_counts().items()):
            for outcome, n in sorted(outcomes.items()):
                out.append(f'gateway_tool_calls_total{{agent="{_esc(agent)}",outcome="{outcome}"}} {n}')

        spend = meter.spend_by_agent(now)
        out += [f"# HELP gateway_spend_usd Spend in the current period ({period_key(now)}).",
                "# TYPE gateway_spend_usd gauge"]
        out += [f'gateway_spend_usd{{agent="{_esc(a)}"}} {spend.get(a, 0.0):.6f}' for a in sorted(config.agents)]

        out += ["# HELP gateway_budget_usd Monthly budget.", "# TYPE gateway_budget_usd gauge"]
        out += [f'gateway_budget_usd{{agent="{_esc(a)}"}} {c.monthly_budget_usd}'
                for a, c in sorted(config.agents.items())]

        out += ["# HELP gateway_agent_status Lifecycle status (1 for the current status).",
                "# TYPE gateway_agent_status gauge"]
        out += [f'gateway_agent_status{{agent="{_esc(a)}",status="{status_of(a).value}"}} 1'
                for a in sorted(config.agents)]

        out += ["# HELP gateway_pending_approvals Approvals waiting for a human.",
                "# TYPE gateway_pending_approvals gauge",
                f"gateway_pending_approvals {approvals.count_pending(now)}",
                "# HELP gateway_audit_records Records in the audit chain.",
                "# TYPE gateway_audit_records counter",
                f"gateway_audit_records {audit.head()[0]}"]
        return "\n".join(out) + "\n"

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app


def app_from_env() -> FastAPI:
    """Factory for `uvicorn --factory agent_gateway.app:app_from_env`."""
    env = os.environ
    config = load_config(env.get("AGENT_GATEWAY_CONFIG", "config/policy.example.yaml"))

    verifier = None
    if env.get("AGENT_GATEWAY_OIDC_ISSUER"):
        verifier = OidcVerifier.from_files(
            issuer=env["AGENT_GATEWAY_OIDC_ISSUER"],
            audience=env.get("AGENT_GATEWAY_OIDC_AUDIENCE", "agent-gateway"),
            public_key_file=env.get("AGENT_GATEWAY_OIDC_PUBLIC_KEY_FILE"),
            jwks_file=env.get("AGENT_GATEWAY_OIDC_JWKS_FILE"),
            roles_claim=env.get("AGENT_GATEWAY_OIDC_ROLES_CLAIM", "roles"),
        )

    return create_app(
        config=config,
        audit_path=env.get("AGENT_GATEWAY_AUDIT", "audit.jsonl"),
        db_path=env.get("AGENT_GATEWAY_DB", "gateway.db"),
        admin_token=env.get("AGENT_GATEWAY_ADMIN_TOKEN"),
        verifier=verifier,
        delegation=DelegationVerifier.from_file(
            issuer=env["AGENT_GATEWAY_DELEGATION_ISSUER"],
            public_key_file=env["AGENT_GATEWAY_DELEGATION_PUBLIC_KEY_FILE"],
        ) if env.get("AGENT_GATEWAY_DELEGATION_ISSUER") else None,
    )
