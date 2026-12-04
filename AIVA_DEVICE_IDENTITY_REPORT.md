# AIVA Device Identity Report

**Investigation date:** 2026-12-01. Read-only; no identity file was changed and no registration was attempted.

## Determination

- **Accessible host:** Windows hostname `Cosmic_004`; HP Pavilion x360 14-ek1xxx, Intel Core i5-1335U (10 cores / 12 logical processors), 16 GiB RAM, Intel Iris Xe Graphics. Current Wi-Fi IPv4 address: `10.198.70.59`.
- **Most strongly supported role:** PC-B. Historical project records identify `Cosmic_004` as PC-B and describe it as the local orchestration / speech synthesis machine. The same host currently has `kokoro-service.py` and `whisper-service.py` child processes, and local port 5050 returned HTTP 200. This mapping is strong documentary/runtime correlation, but not a cryptographic device identity.
- **PC-A:** The repository describes PC-A as the remote AI power/compute workstation and historically assigns it `10.16.177.194`. A single connection attempt to `10.16.177.194:5985` timed out. PC-A is **unavailable for this investigation**; its real hostname and hardware are unknown.
- **PC-B address discrepancy:** Historical PC-B records cite `10.16.177.59`; current `Cosmic_004` is `10.198.70.59`. Android discovery candidates omit the current address and use older subnet addresses. This is consistent with stale network discovery data, but the cause of the address change is not independently established.

## Identity files

| File | Declared identity | Role | Hostname | Git state |
|---|---|---|---|---|
| `.aiva_node_identity.json` | `PC-A` / device ID `device_pc_a_df25104ec306` | `AI_POWER_NODE` | `psking004` | Tracked; last recorded file commit is `6e46c42` (2026-10-20). |
| `.aiva_pc_b_identity.json` | `PC-B` / device ID `device_pc_b_ecb0dc3e073b` | `CPU_LOCAL_NODE` | `psking004` | Ignored by `.gitignore`; local file. |

Both files contain the exact same hostname string and the same `created_at` value, while assigning different node IDs and roles. The file contents establish their intended labels, but **do not establish which physical device owns either ID**. The same creation timestamp/hostname suggests they were generated from or copied from one host context; the specific cause is unknown. No registration was attempted, so duplicate or stale cloud registrations were not inspected.

## Documentary basis

- `docs/AIVA_ADAPTIVE_INTELLIGENCE_SPECIFICATION_AND_REPORT.md:7-8` labels `Cosmic_004`/`10.16.177.59` as PC-B and `10.16.177.194` as PC-A.
- `docs/AIVA_2_BASELINE_AUDIT.md:29-30` repeats those historical addresses and roles, claiming local PC-B Ollama and PC-A WinRM availability at the time of that report.
- `docs/AIVA_DEPLOYMENT_REPORT.md:14-15` describes PC-B as host orchestration/voice and PC-A as remote compute.
- `backend/data/memory/durable_memory.json:16` records PC-B as hostname `COSMIC_004` and an HP Pavilion x360 14-ek1xxx.
- The historical reports are not current availability evidence; their network values differ from the current host address.

## Identity confidence

| Question | Result | Confidence / limitation |
|---|---|---|
| Is accessible `Cosmic_004` PC-A? | No evidence supports PC-A; project docs instead map it to PC-B. | High confidence it is not the documented PC-A compute workstation; physical owner label remains unverified. |
| Is accessible `Cosmic_004` PC-B? | Best-supported answer: yes. | Strong but documentary; identity files conflict and current IP differs from old records. |
| What is PC-A’s actual hostname? | Unknown. | PC-A unavailable. |
| Why do both identity files say `psking004`? | Unknown. | Shared hostname and timestamp indicate common/copy provenance, but no generator or registration history proves why. |
| Which identity file belongs to each physical PC? | Only intended labels are known: node identity file says PC-A; PC-B identity file says PC-B. | Physical binding cannot be safely resolved from these files. |

## Smallest safe resolution

Have the operator confirm the physical labels and current hostnames from each computer’s local Windows sign-in screen or `hostname` output, then compare those values to the two device IDs **without registering either device**. Keep PC-A marked unavailable until it is accessible. Only after this mapping is confirmed should a separately reviewed identity-reconciliation plan be considered.
