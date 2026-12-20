---
adr_ref: ADR-002
title: "TODO — Modelo de Identidade, Proveniência (DAG) e Estados Ortogonais"
---

# ADR-002-TODO

- [x] Definir dataclasses imutáveis e 6 dimensões ortogonais em `src/image_encoder/core/models.py`.
- [x] Implementar geração RFC 9562 UUIDv7 encapsulada (`generate_uuidv7`, `P3-01`) em `src/image_encoder/core/identity.py`.
- [x] Separar `partial_sha256` (filtro de candidatos) de `content_sha256` (identidade exclusiva do Blob).
- [x] Implementar reconciliação de `Location` (`volume_guid`, `probable_move`, `additional_copy`, `new_volume_location`, `unknown_incomplete_scan`) em `src/image_encoder/core/reconcile.py`.
- [x] Implementar deduplicação não-destrutiva L1/L2/L3 e proteção de `Live Photo` incompleta em `src/image_encoder/core/dedup.py`.
- [x] Validar em Python 3.12 e 3.14 (WSL2 + Windows NTFS `E:\`) via `pytest` (`33/33`), `ruff` e `mypy --strict`.
