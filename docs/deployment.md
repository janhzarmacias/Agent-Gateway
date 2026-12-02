# Deployment and operations topology

This page describes the **target** deployment. The code runs as a single instance with durable SQLite state (ADR 0013); moving state to Postgres and sharing rate limits are what make the multi-replica topology real.

## Reference topology

```mermaid
flowchart TB
    subgraph AGENTS["Agent network (no direct route to tools)"]
        A1["Agent A"]
        A2["Agent B"]
    end
    subgraph CTRL["Control plane"]
        LB["Load balancer / ingress<br/>TLS"]
        G1["Gateway replica 1"]
        G2["Gateway replica 2"]
        ST[("Shared state<br/>approvals and spend")]
        AU[("Audit store<br/>append-only + anchored head hash")]
        OBS["Telemetry<br/>metrics, traces, alerts"]
    end
    subgraph TOOLS["Tool network (private endpoints)"]
        T1["Tool backends"]
    end
    HUM["Approvers and SecOps<br/>SSO"]
    GIT["Policy repo<br/>reviewed changes"]

    A1 --> LB
    A2 --> LB
    LB --> G1
    LB --> G2
    G1 --> ST
    G2 --> ST
    G1 --> AU
    G2 --> AU
    G1 --> OBS
    G2 --> OBS
    G1 --> T1
    G2 --> T1
    HUM --> LB
    GIT -->|"deploy"| G1
    GIT -->|"deploy"| G2
```

## Design rules

1. **The gateway is the only route to the tools.** Network policy or private endpoints block agent-to-tool traffic. Tool credentials live with the gateway (secret manager), never with the agent.
2. **Fail closed.** If the gateway or its state is unavailable, agents cannot act. This is deliberate.
3. **Policy as reviewed code.** The policy file is changed by pull request, approved by the agent owner and security, and deployed through the normal pipeline. Rollback is a revert.
4. **Separate credentials.** Agent tokens and the admin credential are distinct; admin access goes through SSO in production.
5. **Secrets.** Only token digests are stored in the policy file; the admin token comes from a secret manager.
6. **Audit durability.** Ship the audit stream to write-once storage and periodically publish the head hash to a second system, so a full rewrite is detectable.

## Run it in a container

A `Dockerfile` and `docker-compose.yml` are included for local and demo use:

```bash
docker compose up --build
# gateway on http://localhost:8080 (admin token from AGENT_GATEWAY_ADMIN_TOKEN, default "change-me")
```

This is a demo setup: single instance, SQLite state on a volume, example policy. The image build runs in CI; it was not built locally while writing this document.

## Scaling and capacity notes

- The gateway is stateless apart from approvals, spend and the audit tail. Once those move to a shared store it scales horizontally behind the load balancer.
- Audit writes are serialised per instance. A shared store must preserve a single ordered chain or use one chain per replica with a documented merge rule.
- Capacity is dominated by the tool calls themselves; the gateway adds an authentication check, a pure policy decision and an audit write per call.
