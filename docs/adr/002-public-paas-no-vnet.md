# ADR-002: Public PaaS Endpoints (No VNet Integration)

**Status**: Accepted  
**Date**: 2026-05-24

## Context

Private endpoints and hub-and-spoke VNet integration provide stronger network isolation but add significant operational complexity and cost. This phase needs to move quickly without a VNet architect on the team.

## Decision

Use public PaaS endpoints with compensating controls:

- Firewall rules scoped to Azure service tags and named IP ranges
- Managed Identities for all service-to-service auth
- AAD-only authentication on SQL databases
- TLS 1.2 minimum everywhere
- RBAC scoped to minimum required permissions

**Do not introduce VNet integration or private endpoints** without revisiting this ADR.

## Consequences

**Positive**:
- Simpler deployment, no VNet peering topology to manage
- No private DNS zone complexity
- Azure service tags cover most service-to-service scenarios

**Negative**:
- Resources are reachable from the public internet (firewall-protected, not absent)
- May need to revisit for prod if compliance requirements tighten

## Revisit Trigger

If a security review flags the public endpoint posture as insufficient, upgrade to private endpoints starting with SQL databases, then Storage. This ADR should be marked Superseded at that point.
