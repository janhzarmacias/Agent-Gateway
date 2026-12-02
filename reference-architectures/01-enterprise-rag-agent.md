# 1. Enterprise RAG agent

## Problem

Employees need answers drawn from internal documents (policies, runbooks, contracts), with sources, without exposing content to people who should not see it, and without the assistant inventing facts.

## When to use it, and when not to

Use it for question answering and drafting over a bounded, governed knowledge base. Do not use it when the answer must be exact and reproducible (use search or a query), or when source documents are unowned and outdated (fix the content first; see [ADR 0010](../adr/0010-when-not-to-use-ai.md)).

## Structure

```mermaid
flowchart LR
    U["User"] --> APP["Assistant app<br/>(user identity)"]
    APP --> AG["RAG agent"]
    AG --> GW["Agent Gateway<br/>tool authorisation"]
    GW --> RET["Retrieval tool"]
    RET --> IDX[("Search index<br/>chunks + embeddings<br/>+ ACL metadata")]
    RET -->|"filter by user's<br/>group membership"| IDX
    AG --> LLM["Model<br/>(routed, pinned)"]
    AG --> OUT["Output checks<br/>citations, groundedness,<br/>PII"]
    OUT --> APP

    subgraph ING["Ingestion pipeline"]
        SRC["Source systems"] --> CLEAN["Parse, clean,<br/>chunk"]
        CLEAN --> ENR["Add ACLs, owner,<br/>freshness"]
        ENR --> IDX
    end

    GW --> AUD[("Audit")]
    AG -.-> EVAL["Eval suite in CI<br/>retrieval + answer quality"]
```

## Components

| Component | Responsibility |
|---|---|
| Ingestion pipeline | Parse, clean and chunk sources; attach **access-control metadata, owner and last-updated date**; remove deleted content |
| Index | Hybrid keyword plus vector search; stores ACL metadata beside every chunk |
| Retrieval tool | Runs **as the user** (delegated identity): the query is filtered by the user's groups before ranking, so unauthorised chunks are never retrieved |
| RAG agent or workflow | Retrieves, composes the answer from retrieved text only, cites sources; abstains when evidence is weak |
| Output checks | Citations present and resolvable, groundedness against retrieved passages, PII and sensitive-label screening |
| Gateway | Authorises the retrieval tool call per agent and per user ([ADR 0008](../adr/0008-agent-identity-and-delegation.md)), meters cost, audits |

## Key decisions

- **Workflow first.** Retrieve, then generate, then check is a fixed pipeline; an agent loop is only added for multi-hop questions ([ADR 0005](../adr/0005-workflow-by-default-agent-when-needed.md)).
- **Security trimming at retrieval, not at generation.** A model cannot reliably un-know a chunk it has seen. Filter before the model sees anything.
- **Abstain over guess.** Return "not found in the sources" when retrieval scores or groundedness fall below threshold.
- **Model routing and pinning** per [ADR 0011](../adr/0011-model-selection-and-routing.md).

## Non-functional requirements

| Attribute | Requirement |
|---|---|
| Security | No chunk returned to a user outside its ACL; retrieval runs with delegated identity; indexed content treated as untrusted input to the model (injection) |
| Latency | Interactive target, for example first token within 2 to 4 seconds; set by user research and measured |
| Cost | Cost per answered question tracked; cache frequent queries and embeddings; small model for rewriting and reranking |
| Quality | Retrieval hit rate, answer correctness, citation validity and abstention correctness measured per release |
| Observability | Trace per question: query, retrieved chunk ids, scores, model, tokens, answer, citations |
| Evolution | Re-index on content change; re-evaluate when embedding model, chunking or ranking changes |

## Failure modes and mitigations

| Failure | Mitigation |
|---|---|
| Stale or deleted document still answers | Freshness metadata, delete propagation, expiry checks |
| ACL drift between source and index | Sync ACLs on a schedule and on change; periodic audit sampling |
| Prompt injection inside a document | Treat retrieved text as data; no tool authority derived from it; action layer is deterministic ([ADR 0007](../adr/0007-layered-guardrails.md)) |
| Confident but ungrounded answer | Groundedness check and abstention threshold |
| Retrieval returns near-duplicates | De-duplication and diversity re-ranking |

## What not to do

- Do not give the index a single service account that sees everything and rely on the prompt to hide content.
- Do not embed secrets or personal data without classification and retention rules.
- Do not ship without a retrieval-level evaluation; most RAG failures are retrieval failures.

## Evaluation focus

Retrieval recall at k, answer correctness against reference answers, citation validity, abstention on unanswerable questions, and adversarial cases (injection in documents, requests for restricted content). See [reference architecture 3](03-eval-pipeline-in-ci.md).

## Platform mapping (examples)

Search and index (for example Azure AI Search or an equivalent), identity for delegated access (an OIDC provider such as Microsoft Entra ID), model hosting (for example Microsoft Foundry), tracing and metrics (an OpenTelemetry-compatible backend). Verify current product capabilities before committing.
