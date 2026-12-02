# Reference architectures

Four reusable designs for governed agentic systems. Each one states when to use it, shows the structure, lists the decisions behind it (linked to the ADRs), and spells out the non-functional requirements, failure modes and what **not** to do.

| # | Architecture | Use it when |
|---|---|---|
| 1 | [Enterprise RAG agent](01-enterprise-rag-agent.md) | An assistant must answer from internal knowledge with citations and respect who may see what |
| 2 | [AI cost observability](02-ai-cost-observability.md) | Several teams call several model providers and nobody can attribute or cap the spend |
| 3 | [Evaluation pipeline in CI](03-eval-pipeline-in-ci.md) | Prompts, models or tools change and you need evidence before release |
| 4 | [Governed multi-agent orchestration](04-governed-multi-agent-orchestration.md) | Work crosses security boundaries or teams and a single agent is not appropriate |

Conventions: diagrams are Mermaid so they render on GitHub and can be edited by any team. Platform names appear only as examples of how a component can be provided; the designs are platform-neutral.
