# Alignment with Microsoft's AI agent governance guidance

Microsoft publishes vendor-neutral-enough guidance on what an organisation should standardise before running AI agents at scale. This page maps Agent Gateway to it. It is a design mapping, not a certification or an endorsement by Microsoft.

Sources:

- [Architecture and governance for AI agents](https://learn.microsoft.com/azure/cloud-adoption-framework/ai-agents/architecture-governance) (Cloud Adoption Framework)
- [Operational standards for AI agents](https://learn.microsoft.com/azure/cloud-adoption-framework/ai-agents/operational-standards) (Cloud Adoption Framework)
- [Study guide for Exam AB-100: Agentic AI Business Solutions Architect](https://learn.microsoft.com/credentials/certifications/resources/study-guides/ab-100), used here as a checklist of what an AI solutions architect is expected to design

## Governance and security

| Guidance theme | In Agent Gateway |
|---|---|
| Every agent is discoverable with an accountable owner and a risk classification | `agents:` inventory in the policy file; `owner` and `risk` are mandatory and shown in the usage report |
| Governance based on risk: autonomy level and impact of an incorrect action | Tool `risk` classes; high-risk tools always require approval |
| Least privilege for agent identity; permissions reflect the actions the agent is authorised to perform | Per-agent allow-list; default deny; per-agent credential |
| Periodic review of permissions | Policy is versioned config reviewed through pull requests |

## Operational standards

| Standard | In Agent Gateway |
|---|---|
| **Knowledge and actions**: which actions an agent may run autonomously versus with human approval | `allowed_tools` (autonomous) versus `approval_required` and high-risk (human approval) |
| **Runtime safeguards** | The gateway is an enforcement layer for *actions*. Content safeguards such as prompt-injection filtering are a separate layer, not included |
| **Testing and evaluation** | Policy, audit chain and API behaviour are unit and integration tested. Agent *quality* evaluation is planned as a separate eval harness |
| **Change management and version management** | Policy lives in git; changes are reviewed and traceable |
| **Retirement**: disable execution and revoke permissions | `retire` is permanent and the agent is denied on every later call |
| **Telemetry**: scale depth with risk; extra records for consequential actions | Every decision is audited; approval events carry the approver and the argument digest. OpenTelemetry export is planned |
| **Incident response**: suspend an agent, define who can approve recovery | `suspend` is immediate; `resume` needs the admin credential and records the actor |
| **Cost management**: spending thresholds, per-agent attribution, cost per successful task | `monthly_budget_usd` hard cap; spend attributed per agent; `cost_per_executed_call_usd` in the usage report |

## AB-100 architect skills this project exercises

From the exam's skills measured, as examples of deliverables an architect owns:

- Design security for agents
- Design governance for agents
- Design audit trails (here for tool actions)
- Recommend the process and tools required for monitoring agents
- Design the ALM process for agents (here: policy as reviewed, versioned configuration)
- Analyse solution vulnerabilities and mitigations, including prompt manipulation (see the [threat model](threat-model.md))

## Where it differs on purpose

Microsoft's guidance is platform-aware (Entra Agent ID, Agent 365, Purview, Defender). Agent Gateway is a small open reference of the *pattern*, independent of any platform, so the same control can sit in front of agents built on any framework.
