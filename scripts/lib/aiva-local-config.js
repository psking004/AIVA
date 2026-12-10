/**
 * Local, per-PC configuration for the AIVA PC agents (PC-A / PC-B).
 *
 * Secrets are never baked into the build. Each PC supplies its own values:
 *   - device key:  env AIVA_DEVICE_KEY, else first line of %APPDATA%\AIVA\device.key
 *   - server URL:  env AIVA_BACKEND_URL, else first line of %APPDATA%\AIVA\server.url
 *   - identity:    env AIVA_IDENTITY_FILE, else the legacy file in the working
 *                  directory, else %APPDATA%\AIVA\<role>-identity.json (created on first run)
 */
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");

function configDir() {
  const appData =
    process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
  return path.join(appData, "AIVA");
}

/** First non-empty line of %APPDATA%\AIVA\<name>, trimmed (BOM stripped), or "". */
function readConfigLine(name) {
  try {
    const file = path.join(configDir(), name);
    if (!fs.existsSync(file)) return "";
    const raw = fs.readFileSync(file, "utf8").replace(/^\uFEFF/, "");
    const line = raw.split(/\r?\n/).map((l) => l.trim()).find((l) => l.length > 0);
    return line || "";
  } catch {
    return "";
  }
}

/** Fill AIVA_DEVICE_KEY / AIVA_BACKEND_URL from files when the env vars are missing. */
function applyLocalConfig() {
  if (!(process.env.AIVA_DEVICE_KEY || "").trim()) {
    const key = readConfigLine("device.key");
    if (key) process.env.AIVA_DEVICE_KEY = key;
  }
  if (!(process.env.AIVA_BACKEND_URL || "").trim()) {
    const url = readConfigLine("server.url");
    if (/^https?:\/\//i.test(url)) process.env.AIVA_BACKEND_URL = url.replace(/\/+$/, "");
  }
}

/**
 * Resolve the identity file for a node. Returns { identityFile, tokenFile }.
 * When no identity exists anywhere, a fresh one is created in %APPDATA%\AIVA.
 */
function resolveIdentity(nodeId, legacyIdentityFiles, legacyTokenFile) {
  const slug = nodeId.toLowerCase(); // "pc-a" | "pc-b"
  if (process.env.AIVA_IDENTITY_FILE) {
    return { identityFile: process.env.AIVA_IDENTITY_FILE, tokenFile: legacyTokenFile };
  }
  for (const f of legacyIdentityFiles) {
    if (fs.existsSync(f)) return { identityFile: f, tokenFile: legacyTokenFile };
  }
  const dir = configDir();
  const identityFile = path.join(dir, `${slug}-identity.json`);
  const tokenFile = path.join(dir, `${slug}-tokens.json`);
  if (!fs.existsSync(identityFile)) {
    fs.mkdirSync(dir, { recursive: true });
    const identity = {
      device_id: `device_win_${crypto.randomBytes(6).toString("hex")}`,
      node_id: nodeId,
      hostname: os.hostname(),
      created_at: Math.floor(Date.now() / 1000),
    };
    fs.writeFileSync(identityFile, JSON.stringify(identity, null, 2), "utf8");
    console.log(`Created new ${nodeId} identity at ${identityFile}`);
  }
  return { identityFile, tokenFile };
}

module.exports = { configDir, readConfigLine, applyLocalConfig, resolveIdentity };
