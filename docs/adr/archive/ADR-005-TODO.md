---
adr_ref: ADR-005
title: "TODO — Topologias Configuráveis, Staging e Cold Archive em Shards ZIP"
---

# ADR-005-TODO

- [x] Implementar identidade persistente de volumes (`.image-encoder-volume.json`, `GetVolumeInformationW`, `findmnt`) sem fallback silencioso para letra de unidade em `src/image_encoder/core/volume.py`.
- [x] Implementar cópia defensiva streaming com `fsync`, pré/pós-stat e verificação SHA-256 em `src/image_encoder/core/transfer.py`.
- [x] Implementar pipeline `IN → WORK → OUT` retomável com proteção contra conflito e mutação de origem em `src/image_encoder/core/ingest.py`.
- [x] Implementar empacotador ZIP `STORE` + `ZIP64` streaming, verificação integral SHA-256 independente do SQLite, promoção atômica sem sobrescrita (`os.link()` → `os.rename()` no Windows → fail-closed em POSIX) e reconciliação pós-falha em `src/image_encoder/core/archiver.py`.
- [x] Validar matriz completa incluindo concorrência (`W7`) e fallback (`W4`) em Python 3.12 e 3.14 (WSL2 + Windows NTFS `E:\`).
