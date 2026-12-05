"use strict";
/**
 * Real capability discovery for AIVA compute nodes. Nothing here is assumed or hardcoded:
 *  - models come from the local Ollama server (/api/tags)
 *  - benchmark tokens/sec comes from an actual generation (/api/generate eval stats)
 *  - GPU/CUDA comes from nvidia-smi
 * Every function degrades to "nothing available" on failure, never to a guess.
 */
const { spawnSync } = require("child_process");

const OLLAMA_URL = (process.env.OLLAMA_BASE_URL || "http://127.0.0.1:11434").replace(/\/$/, "");

async function fetchJson(url, options = {}, timeoutMs = 10000) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...options, signal: ctrl.signal });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  } finally {
    clearTimeout(t);
  }
}

/** Installed Ollama model names, or [] if Ollama is unreachable. */
async function discoverOllamaModels() {
  try {
    const data = await fetchJson(`${OLLAMA_URL}/api/tags`, {}, 5000);
    return (data.models || []).map((m) => m.name).filter(Boolean);
  } catch {
    return [];
  }
}

/** Measure real generation speed. Returns {model, tokensPerSecond, measuredAt} or null. */
async function benchmarkOllamaModel(model) {
  try {
    const data = await fetchJson(
      `${OLLAMA_URL}/api/generate`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model,
          prompt: "Count from one to twenty in words.",
          stream: false,
          options: { num_predict: 48, temperature: 0 },
        }),
      },
      180000
    );
    const tokens = Number(data.eval_count);
    const seconds = Number(data.eval_duration) / 1e9;
    if (!Number.isFinite(tokens) || !Number.isFinite(seconds) || tokens <= 0 || seconds <= 0) return null;
    return { model, tokensPerSecond: Number((tokens / seconds).toFixed(2)), measuredAt: Date.now() };
  } catch {
    return null;
  }
}

/** NVIDIA GPU details via nvidia-smi, or hasCuda:false if unavailable. */
function detectNvidiaGpu() {
  try {
    const r = spawnSync(
      "nvidia-smi",
      ["--query-gpu=name,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
      { encoding: "utf8", timeout: 8000 }
    );
    if (r.status !== 0 || !r.stdout) return { hasCuda: false, deviceCount: 0, deviceName: "none", vramMb: 0, utilizationPercent: 0 };
    const rows = r.stdout.trim().split(/\r?\n/).map((l) => l.split(",").map((x) => x.trim()));
    const [name, mem, util] = rows[0];
    return {
      hasCuda: true,
      deviceCount: rows.length,
      deviceName: name,
      vramMb: Number(mem) || 0,
      utilizationPercent: Number(util) || 0,
    };
  } catch {
    return { hasCuda: false, deviceCount: 0, deviceName: "none", vramMb: 0, utilizationPercent: 0 };
  }
}

module.exports = { OLLAMA_URL, discoverOllamaModels, benchmarkOllamaModel, detectNvidiaGpu };
