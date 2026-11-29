---
id: system-design-patterns
name: System Design Pattern Detector
category: pattern
phase: reduce
priority: 10
triggers:
  any_regex: ["outbox", "saga", "cqrs", "event[_ -]?sourc", "circuit[_ -]?breaker", "gateway", "bff", "sidecar", "publish\\(", "subscribe\\(", "consume"]
  any_imports: ["kafka", "pika", "redis", "celery"]
  any_technologies: ["Kafka", "RabbitMQ", "Event Stream"]
output_schema:
  patterns:
    - pattern_name: "Transactional Outbox | CQRS | Saga | Event Sourcing | API Gateway | BFF | Sidecar | Circuit Breaker | Pub/Sub"
      participants: ["string (service names)"]
      evidence_refs: ["string (relative path, optionally :line)"]
      rationale: "string"
grounding:
  - key: patterns
    mode: entities
    kind: component
    name_field: pattern_name
    label_prefix: pattern
    evidence_field: evidence_refs
    participants_field: participants
---

## Objective
Using the Stage-1 per-service summaries and their skill detections, identify macro and micro architectural patterns that span service boundaries.

## Detection Heuristics
1. **Transactional Outbox**: a service owns an outbox/events table AND a relay/publisher component publishes those rows to a broker.
2. **Saga**: multiple services publish and subscribe to each other's events in a chain with compensating actions.
3. **CQRS**: separate read-model and write-model components/tables for the same aggregate.
4. **Event Sourcing**: an append-only event store is the source of truth for an aggregate.
5. **API Gateway / BFF**: a single ingress service fans out to several downstream services or tailors APIs per client type.
6. **Sidecar / Circuit Breaker**: companion proxy containers or resilience wrappers around outbound calls.

## Strict Grounding Rules
- Name at least two `participants` for distributed patterns and cite real files in `evidence_refs`.
- Report a pattern only when the summaries show at least two corroborating signals; otherwise omit it. Entries without a verifiable file are discarded.
