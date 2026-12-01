# Business case and build / buy / extend

An architect has to answer "should we build this at all?" before "how?". This page does that, with the numbers laid out so they can be challenged.

## Problem statement

Teams are starting to give AI agents the ability to act: read tickets, change records, move money. Without a shared control point, each team decides alone what its agents may do, who approves, how spend is tracked and what evidence exists afterwards. The risk is not that agents fail; it is that nobody can say what they did or stop them quickly.

## Stakeholders and what each needs

| Stakeholder | Needs |
|---|---|
| Business owner of a process | Agents that automate work without surprising side effects |
| Agent owner (engineering team) | A simple way to ship an agent with clear limits, not a ticket queue |
| Security and risk | Least privilege, a kill switch, evidence for audits |
| Compliance and legal | Traceability of consequential actions and of who approved them |
| Finance | Spend attributed per agent, with a cap |
| Platform team | One component to run, not one control stack per framework |

## Value hypothesis

A shared gateway lowers three costs: the expected loss from agent misuse, the manual effort of reviewing each agent's permissions and behaviour, and the delay teams face before they are allowed to go live.

## Options

| Option | What it means | Strengths | Weaknesses |
|---|---|---|---|
| **Extend** platform-native controls | Use the controls of the platform the agents already run on (identity, guardrails, admin centre) | Least effort, supported, integrated | Coverage stops at the platform boundary; mixed-framework estates end up with several control stacks |
| **Buy** a commercial AI gateway | Adopt a product that mediates agent and model traffic | Fast, maintained, often broad features | Licence cost, vendor lock-in, may not fit approval or audit needs |
| **Build** a thin gateway | Own a small control point (this project) | Fits exactly, framework-neutral, cheap to run | Build and maintenance cost, security responsibility sits with you |

### Decision criteria

Choose **extend** when nearly all agents live on one platform and its controls cover your risk. Choose **buy** when the estate is mixed and the product meets your approval and audit requirements. Choose **build** only when requirements are specific (for example frozen-argument approvals or a custom audit regime), the estate is large enough to repay the cost, or no product fits.

This repository is a **reference** for the build option and for the *pattern* that any of the three must implement. In many organisations the right answer is extend or buy, with this design used as the checklist to evaluate them.

## ROI and TCO model

> **All figures below are illustrative assumptions, not measurements.** Replace them with your own data before using the conclusion.

Formulas:

```
annual benefit = agents x review_hours x (1 - residual) x hourly_rate
               + agents x incident_rate x share_prevented x cost_per_incident
build cost     = person_weeks x loaded_weekly_cost
annual run     = infrastructure + operating_FTE_share x FTE_cost
3-year ROI     = (3 x annual benefit - (build + 3 x annual run)) / (build + 3 x annual run)
```

Assumptions:

| Input | Value |
|---|---|
| Manual review effort per agent per year | 24 h, of which 40 percent remains with a gateway |
| Loaded hourly rate | 60 USD |
| Agent misuse incidents | 1 per 6 agents per year |
| Share of incidents prevented or contained | 60 percent |
| Cost per incident | 15,000 USD |
| Build effort | 8 person-weeks at 5,000 USD |
| Run cost | 3,000 USD infrastructure plus 0.2 FTE at 120,000 USD |

Result: about 2,364 USD of benefit per agent per year against a fixed cost of 40,000 USD to build and 27,000 USD a year to run.

| Agents | Annual net (steady state) | 3-year ROI | Payback |
|---|---|---|---|
| 12 | 1,368 USD | -30 percent | not within 3 years |
| 17 | 13,188 USD | about 0 percent | about 36 months |
| 30 | 43,920 USD | 76 percent | about 11 months |
| 50 | 91,200 USD | 193 percent | about 5 months |

**Reading it:** with these assumptions a custom gateway only pays back above roughly 17 agents. Below that, extend or buy. The conclusion is sensitive to the incident rate and cost per incident, so those are the two numbers to validate first.

## Recommendation

Start with the cheapest option that covers the highest-risk agents (extend or buy). Adopt the gateway pattern, and this implementation if needed, once the number of agents or the audit requirements justify it. In every case use the [governance mapping](caf-alignment.md) and the [threat model](threat-model.md) as the acceptance checklist.
