---
id: tech-stack-runtime
name: Tech Stack & Runtime Detector
category: tech
phase: map
priority: 40
triggers:
  any_files: ["pyproject.toml", "package.json", "go.mod", "pom.xml", "Dockerfile", "Cargo.toml", "build.gradle"]
  any_paths: ["**/*.tf", "**/docker-compose*.yml", "**/k8s/**", "**/helm/**"]
  any_imports: ["sqlalchemy", "psycopg", "psycopg2", "pymongo", "redis", "kafka", "pika", "boto3", "fastapi", "flask", "django"]
output_schema:
  runtime: "string (e.g. Python 3.12, Node 20, Go 1.22, JVM 21)"
  framework: "string (e.g. FastAPI, Spring Boot, Express, React)"
  datastores: ["string (e.g. PostgreSQL, Redis, MongoDB)"]
  messaging: ["string (e.g. Kafka, RabbitMQ, SQS)"]
  infra_primitives: ["string (e.g. Docker, Kubernetes, Terraform, Lambda)"]
grounding:
  - {key: runtime, mode: service_attributes, label_prefix: tech}
  - {key: framework, mode: service_attributes, label_prefix: tech}
  - {key: datastores, mode: service_attributes, label_prefix: tech}
  - {key: messaging, mode: service_attributes, label_prefix: tech}
  - {key: infra_primitives, mode: service_attributes, label_prefix: tech}
---

## Objective
Identify the concrete runtime, framework, datastores, brokers, and infrastructure primitives used by this bounded service, going beyond what manifest files literally list.

## Detection Heuristics
1. **Runtime**: infer from manifest markers (`pyproject.toml` -> Python, `package.json` -> Node, `go.mod` -> Go, `pom.xml` / `build.gradle` -> JVM) and `FROM` base images.
2. **Framework**: infer from imports and decorators (`fastapi` + `@router.*`, `flask` + `@bp.route`, Express `app.get(...)`).
3. **Datastores**: infer from SDK imports and connection-string style identifiers (SQLAlchemy/psycopg -> PostgreSQL/relational, pymongo -> MongoDB, redis -> Redis).
4. **Messaging**: infer from `kafka`, `pika`/AMQP, SQS/SNS client imports and `publish` / `subscribe` calls.
5. **Infra primitives**: infer from Dockerfiles, Compose, Kubernetes/Helm manifests, and Terraform resources.

## Strict Grounding Rules
- Report only technologies backed by an import, manifest entry, or interface stub in the provided context.
- Prefer concise canonical product names. Omit a key rather than guessing.
