---
id: adapter-and-integration-patterns
name: Adapter & Integration Pattern Detector
category: adapter
phase: map
priority: 20
triggers:
  any_imports: ["abc", "typing.Protocol", "httpx", "requests", "boto3", "sqlalchemy", "kafka", "pika"]
  any_paths: ["**/adapters/**", "**/plugins/**", "**/repositories/**", "**/clients/**", "**/webhooks/**"]
output_schema:
  adapters:
    - type: "inbound | outbound"
      pattern: "Repository | Anti-Corruption Layer | Gateway Client | Event Publisher | Event Consumer | Plugin Registry | Webhook Consumer"
      port_name: "string"
      implementation: "string"
      external_dependency: "string"
      evidence_file: "string (relative path, optionally :line)"
grounding:
  - key: adapters
    mode: entities
    kind: component
    name_field: implementation
    label_field: pattern
    label_prefix: adapter
    evidence_field: evidence_file
---

## Objective
Analyze the AST interface stubs and file paths for this bounded service to classify every architectural boundary using Ports & Adapters (Hexagonal Architecture) terminology.

## Detection Heuristics
1. **Plugin / Strategy Registry**: an Abstract Base Class (`ABC`) or `Protocol` paired with a registry/factory mapping string keys to concrete subclasses.
2. **Repository Adapter**: classes abstracting SQL/NoSQL queries behind domain-named methods (`get_by_id`, `save`, `list_*`) instead of exposing raw ORM sessions to routes.
3. **Anti-Corruption Layer (ACL)**: outbound HTTP/gRPC/SDK clients that translate external DTOs into internal domain models before returning.
4. **Event Adapter**: distinguish **Transactional Outbox** (event written to a DB table in the same transaction) from **Direct Broker Publish** (producer called in the request lifecycle).

## Strict Grounding Rules
- Only report patterns backed by concrete class/function signatures in the provided AST stubs.
- Cite the exact relative file path in `evidence_file`. Do not infer patterns from folder names alone when no implementation exists. Entries without a verifiable file are discarded.
