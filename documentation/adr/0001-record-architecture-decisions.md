# 0001. Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 0

## Context
The platform combines many components (Spark, Iceberg, a catalog, object storage, Airflow,
Kubernetes, an LLM service). Many choices are hard to reverse and the reasoning behind them
is easily lost. The project is also a learning vehicle: the *why* matters as much as the code.

## Decision
Every significant architectural decision is recorded as a short ADR in `documentation/adr/`,
numbered sequentially, using [the template](0000-template.md). ADRs are immutable once
accepted; a changed decision gets a new ADR that supersedes the old one.

"Significant" means: hard to reverse, affects more than one component, chooses between
credible alternatives, or constrains future phases (versions, formats, interfaces, security).

## Consequences
- Reviewers and future-us can see what was considered and why.
- Small overhead per decision; kept short on purpose (one page).
