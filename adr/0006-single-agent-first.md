# ADR 0006: Start with a single agent; split only for a stated reason

- Status: accepted
- Date: 2026-12-01

## Context

Multi-agent designs (a supervisor with specialists, peer agents, pipelines of agents) look natural on a whiteboard. In practice each extra agent adds model calls, latency, hand-off failure modes and evaluation surface. The Microsoft Cloud Adoption Framework decision tree for agents expresses the same caution: unless the system is low complexity, start with a single-agent test, and go straight to multiple agents only when the use case crosses security or compliance boundaries, involves several teams or is known to need growth.

## Decision

Begin with one agent and a clear tool set. Split into several agents only for one of these reasons, recorded in the design:

1. **Different security or compliance boundary.** The sub-task needs a different identity, data scope or approval policy (for example one agent reads customer data, another can issue refunds).
2. **Different ownership.** Separate teams own, release and are accountable for different capabilities.
3. **Tool overload.** One agent's tool set is large enough that measured tool-selection accuracy falls below the target.
4. **Parallelism or isolation.** Independent sub-tasks can run concurrently, or a failure must not contaminate shared context.

Every agent in a multi-agent system has its own identity, its own policy entry in the gateway and its own evaluation suite. Hand-offs between agents are tool calls and pass through the gateway like any other action.

## Alternatives considered

- **Supervisor plus specialists from day one.** Higher cost and more failure modes before any evidence they are needed.
- **One agent with every tool.** Simple, but mixes security scopes and degrades tool selection as the catalogue grows.

## Consequences

- Cost and latency stay predictable early; complexity is added with evidence.
- The security-boundary reason ties directly to least privilege: splitting is often a permissions decision, not a prompt-engineering one.
- Multi-agent evaluation needs both per-agent suites and end-to-end scenarios (see the reference architecture for governed multi-agent orchestration).
