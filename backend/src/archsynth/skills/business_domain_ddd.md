---
id: business-domain-ddd
name: Business Domain & DDD Detector
category: domain
phase: map
priority: 30
triggers:
  any_paths: ["**/models/**", "**/domain/**", "**/entities/**", "**/*model*.py", "**/*schema*.sql", "**/api/**", "**/routes*"]
  any_files: ["README.md", "openapi.yaml", "openapi.yml", "openapi.json"]
  any_regex: ["__tablename__", "class \\w+\\((?:Base|BaseModel|Model)\\)", "CREATE TABLE"]
output_schema:
  bounded_context: "string (the domain this service owns)"
  subdomain_type: "core | supporting | generic"
  aggregates: ["string (aggregate roots, e.g. Order, Invoice)"]
  ubiquitous_terms: ["string (domain vocabulary used consistently in code/docs)"]
grounding:
  - {key: bounded_context, mode: service_attributes, label_prefix: domain}
  - {key: subdomain_type, mode: service_attributes}
  - {key: aggregates, mode: service_attributes, label_prefix: aggregate}
  - {key: ubiquitous_terms, mode: terms}
---

## Objective
Infer the bounded context, subdomain classification, aggregates, and ubiquitous language of this service using Domain-Driven Design vocabulary.

## Detection Heuristics
1. **Bounded context**: the business capability named by the service folder, README purpose statement, and OpenAPI `tags` / `info.title`.
2. **Aggregates**: ORM models / entity classes / SQL tables that carry identity and are referenced by write APIs (e.g. `Order`, `Payment`).
3. **Subdomain type**: *core* when the service encodes differentiating business rules; *supporting* when it enables core flows (notifications, reporting); *generic* when it is commodity capability (auth, billing gateways).
4. **Ubiquitous terms**: nouns that recur across class names, route paths, table names, and README/ADR text.

## Strict Grounding Rules
- Derive terms only from names present in the provided stubs, routes, tables, README, or ADR text.
- If the domain is unclear, omit `bounded_context` instead of inventing one.
