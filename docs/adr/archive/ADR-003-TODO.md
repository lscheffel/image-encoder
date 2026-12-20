---
adr_ref: ADR-003
title: "TODO — Hierarquia de Persistência: SQLite (WAL) + Manifestos Selados"
---

# ADR-003-TODO

- [x] Implementar migrações versionadas `v1`, `v2` e `v3` com FK/CHECK constraints em `src/image_encoder/persistence/migrations.py`.
- [x] Implementar `CatalogDatabase` (`WAL`, `synchronous=FULL`, `foreign_keys=ON`, `backup_to()` online com fechamento explícito de `dst_conn` para Windows NTFS, `checkpoint_and_close()`) em `src/image_encoder/persistence/database.py`.
- [x] Implementar `LedgerRepository` com exportação atômica `.sha256` (`vault-manifest.jsonl` e `archive-manifest.jsonl`) e `rebuild_from_manifests()` em `src/image_encoder/persistence/repositories.py`.
- [x] Validar integridade, backup online, reconstrução sem `.db` anterior e rejeição de manifesto adulterado em Python 3.12 e 3.14 (WSL2 + Windows NTFS `E:\`).
