# AIVA on Windows (PC-A / PC-B)

Built by `.github/workflows/windows-exe.yml` (Actions -> "Windows EXE" -> latest run -> Artifacts).

- `aiva-desktop-windows` -> `AIVA-Windows-Setup.exe` (NSIS installer, unsigned: SmartScreen shows
  "Windows protected your PC" -> More info -> Run anyway).
- `aiva-pc-agents-windows` -> `aiva-pc-a-agent.exe`, `aiva-pc-b-agent.exe` (headless console agents,
  an alternative to the desktop app; run one OR the desktop app on a PC, not both).

## Per-PC configuration (nothing secret is baked into the builds)

Folder: `%APPDATA%\AIVA` (paste that into Explorer's address bar). Env vars win over files.

| File         | Env var            | Content                                                        |
|--------------|--------------------|----------------------------------------------------------------|
| `device.key` | `AIVA_DEVICE_KEY`  | that PC's key (= server `AIVA_DEVICE_KEY_PCA` or `_PCB`), first line |
| `server.url` | `AIVA_BACKEND_URL` | optional, default `https://aiva-yitg.onrender.com`             |
| `node.role`  | `AIVA_NODE_ROLE`   | desktop app only, optional: `A` or `B` (default: NVIDIA GPU = A, else B) |

PowerShell, on PC-A (use the PC-B key on PC-B):

```powershell
New-Item -ItemType Directory -Force "$env:APPDATA\AIVA" | Out-Null
Set-Content -NoNewline -Path "$env:APPDATA\AIVA\device.key" -Value "<PC-A key>"
```

Restart AIVA (tray icon -> Quit, then start it again) after adding or changing the key.

The agent exes keep their identity in `%APPDATA%\AIVA\pc-a-identity.json` / `pc-b-identity.json`
(created on first run) unless a legacy `.aiva_node_identity.json` / `.aiva_pc_b_identity.json`
exists in the folder they are started from.
