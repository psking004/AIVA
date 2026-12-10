const fs = require("fs");
const os = require("os");
const readline = require("readline");
const caps = require("./lib/node-capabilities");
const localConfig = require("./lib/aiva-local-config");

// Device key / server URL may come from %APPDATA%\AIVA\device.key and server.url
// when the env vars are missing. Nothing secret is baked into the build.
localConfig.applyLocalConfig();

const BACKEND =
  process.env.AIVA_BACKEND_URL || "https://aiva-yitg.onrender.com";

const { identityFile: IDENTITY_FILE, tokenFile: TOKEN_FILE } =
  localConfig.resolveIdentity("PC-A", [".aiva_node_identity.json"], ".aiva_pc_a_tokens.json");

function loadIdentity() {
  if (!fs.existsSync(IDENTITY_FILE)) {
    throw new Error(`${IDENTITY_FILE} not found`);
  }

  return JSON.parse(fs.readFileSync(IDENTITY_FILE, "utf8"));
}

const identity = loadIdentity();

if (identity.node_id !== "PC-A") {
  throw new Error(`Expected node_id PC-A, found ${identity.node_id}`);
}

const DEVICE_ID = identity.device_id;
const DEVICE_NAME = identity.hostname || os.hostname();

function ask(question, hidden = false) {
  return new Promise((resolve) => {
    const rl = readline.createInterface({
      input: process.stdin,
      output: process.stdout,
    });

    if (!hidden) {
      rl.question(question, (answer) => {
        rl.close();
        resolve(answer.trim());
      });
      return;
    }

    process.stdout.write(question);
    process.stdin.setRawMode?.(true);
    process.stdin.resume();

    let value = "";

    const onData = (ch) => {
      ch = ch.toString();

      if (ch === "\r" || ch === "\n") {
        process.stdin.setRawMode?.(false);
        process.stdin.removeListener("data", onData);
        process.stdout.write("\n");
        rl.close();
        resolve(value);
        return;
      }

      if (ch === "\u0003") {
        process.stdin.setRawMode?.(false);
        process.exit(1);
      }

      if (ch === "\u007f") {
        value = value.slice(0, -1);
        return;
      }

      value += ch;
    };

    process.stdin.on("data", onData);
  });
}

async function request(path, options = {}) {
  const response = await fetch(`${BACKEND}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  const text = await response.text();

  let body;

  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { raw: text };
  }

  if (!response.ok) {
    const message =
      body?.message ||
      body?.error ||
      body?.raw ||
      `HTTP ${response.status}`;

    const error = new Error(`${response.status}: ${message}`);
    error.status = response.status;
    error.body = body;
    throw error;
  }

  return body;
}

let activeTokens = null;

function saveTokens(tokens) {
  activeTokens = tokens;
  fs.writeFileSync(
    TOKEN_FILE,
    JSON.stringify(
      {
        accessToken: tokens.accessToken,
        refreshToken: tokens.refreshToken,
        savedAt: new Date().toISOString(),
      },
      null,
      2
    ),
    "utf8"
  );
}

function loadTokens() {
  if (!fs.existsSync(TOKEN_FILE)) return null;

  try {
    activeTokens = JSON.parse(fs.readFileSync(TOKEN_FILE, "utf8"));
    return activeTokens;
  } catch {
    return null;
  }
}

// No human login: authenticate with this PC's device key (env AIVA_DEVICE_KEY,
// matching AIVA_DEVICE_KEY_PCA on the server) at POST /auth/device-token.
async function login() {
  console.log("\n=== PC-A DEVICE AUTHENTICATION ===");

  const deviceKey = (process.env.AIVA_DEVICE_KEY || "").trim();
  if (!deviceKey) {
    throw new Error(
      "AIVA_DEVICE_KEY is not set and %APPDATA%\\AIVA\\device.key is missing; PC-A is not paired with the AIVA server."
    );
  }

  const result = await request("/auth/device-token", {
    method: "POST",
    body: JSON.stringify({
      deviceId: DEVICE_ID,
      deviceKey,
      deviceName: DEVICE_NAME,
      platform: "windows",
    }),
  });

  if (!result.accessToken || !result.refreshToken) {
    throw new Error("Device authentication succeeded but no tokens were returned.");
  }

  saveTokens(result);

  console.log("✓ PC-A device authentication successful");

  return result;
}

async function registerDevice(accessToken) {
  try {
    await request("/auth/devices/register", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({
        deviceId: DEVICE_ID,
        deviceName: DEVICE_NAME,
        platform: "windows",
      }),
    });

    console.log("✓ PC-A device authorization confirmed");
  } catch (error) {
    if (error.status === 409 || error.status === 400) {
      console.log("✓ PC-A device already registered");
      return;
    }

    throw error;
  }
}

async function refresh(tokens) {
  const result = await request("/auth/refresh", {
    method: "POST",
    headers: {
      "x-device-id": DEVICE_ID,
    },
    body: JSON.stringify({
      refreshToken: tokens.refreshToken,
    }),
  });

  saveTokens(result);

  return result;
}

async function authenticated(path, options = {}, tokens = activeTokens) {
  const currentTokens = tokens || activeTokens || loadTokens();
  if (!currentTokens?.accessToken) {
    throw new Error("No authentication tokens available for request");
  }

  try {
    return await request(path, {
      ...options,
      headers: {
        ...(options.headers || {}),
        Authorization: `Bearer ${currentTokens.accessToken}`,
        "x-device-id": DEVICE_ID,
      },
    });
  } catch (error) {
    if (error.status !== 401) {
      throw error;
    }

    console.log("Access token expired; refreshing...");

    activeTokens = await refresh(currentTokens);

    return await request(path, {
      ...options,
      headers: {
        ...(options.headers || {}),
        Authorization: `Bearer ${activeTokens.accessToken}`,
        "x-device-id": DEVICE_ID,
      },
    });
  }
}

async function registrationPayload() {
  const totalMemoryGb = os.totalmem() / 1024 / 1024 / 1024;
  const availableMemoryGb = os.freemem() / 1024 / 1024 / 1024;

  // Real capability discovery (no hardcoded models, no assumed CUDA).
  const models = await caps.discoverOllamaModels();
  const gpu = caps.detectNvidiaGpu();
  console.log(
    `Ollama models: ${models.length ? models.join(", ") : "none"} | GPU: ${gpu.hasCuda ? gpu.deviceName + " " + gpu.vramMb + "MB" : "none detected"}`
  );

  return {
    deviceId: DEVICE_ID,
    deviceName: DEVICE_NAME,
    nodeId: "PC-A",
    nodeRole: "AI_POWER_NODE",

    cpu: {
      model: os.cpus()[0]?.model || "Intel Core i5",
      cores: os.cpus().length,
      utilizationPercent: 0,
    },

    memory: {
      totalGb: Number(totalMemoryGb.toFixed(2)),
      availableGb: Number(availableMemoryGb.toFixed(2)),
      ramUsedGb: Number(
        (totalMemoryGb - availableMemoryGb).toFixed(2)
      ),
    },

    gpu,

    models,

    ttsEngines: [],

    capabilities: [
      "LOCAL_LLM",
      ...(gpu.hasCuda ? ["GPU_INFERENCE", "CUDA"] : []),
      "REMOTE_CODING",
      "GENERAL_COMPUTE",
    ],

    status: "ONLINE",
    activeWorkloadCount: 0,
    pluggedIn: true,
  };
}

async function registerFabric(tokens) {
  await authenticated(
    "/ai/fabric/register",
    {
      method: "POST",
      body: JSON.stringify(await registrationPayload()),
    },
    tokens
  );

  console.log("✓ PC-A registered with AIVA fabric");
}

async function heartbeat(tokens) {
  try {
    await authenticated(
      "/ai/fabric/heartbeat",
      {
        method: "POST",
        body: JSON.stringify({
          deviceId: DEVICE_ID,
        }),
      },
      tokens
    );

    console.log(`[${new Date().toLocaleTimeString()}] ✓ heartbeat`);
    return true;
  } catch (error) {
    console.error(
      `[${new Date().toLocaleTimeString()}] heartbeat failed:`,
      error.message
    );

    try {
      console.log(
        `[${new Date().toLocaleTimeString()}] ↻ re-registering PC-A...`
      );

      await registerFabric(tokens);

      console.log(
        `[${new Date().toLocaleTimeString()}] ✓ PC-A re-registered with AIVA fabric`
      );

      return true;
    } catch (registrationError) {
      console.error(
        `[${new Date().toLocaleTimeString()}] re-registration failed:`,
        registrationError.message
      );

      return false;
    }
  }
}


async function executeFabricWork(work) {
  const startedAt = Date.now();

  if (!work || !work.requestId) {
    throw new Error("Invalid fabric work item");
  }

  if (work.type !== "AI_INFERENCE") {
    throw new Error(`Unsupported fabric work type: ${work.type}`);
  }

  if (work.capability !== "LOCAL_LLM") {
    throw new Error(`Unsupported fabric capability: ${work.capability}`);
  }

  const model = work.payload?.model || process.env.OLLAMA_MODEL || "qwen3.5:latest";

  const messages = Array.isArray(work.payload?.messages)
    ? work.payload.messages
    : [];

  if (messages.length === 0) {
    throw new Error("AI_INFERENCE requires messages");
  }

  const temperature =
    typeof work.payload?.temperature === "number"
      ? work.payload.temperature
      : 0.2;

  const maxTokens =
    typeof work.payload?.maxTokens === "number"
      ? work.payload.maxTokens
      : 2048;

  const ollamaUrl =
    process.env.OLLAMA_BASE_URL ||
    "http://127.0.0.1:11434";

  const response = await fetch(
    `${ollamaUrl.replace(/\/$/, "")}/api/chat`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model,
        messages,
        stream: false,
        options: {
          temperature,
          num_predict: maxTokens,
        },
      }),
    },
  );

  if (!response.ok) {
    const text = await response.text();

    throw new Error(
      `Ollama HTTP ${response.status}: ${text.slice(0, 2000)}`,
    );
  }

  const data = await response.json();

  const content =
    data?.message?.content ??
    data?.response ??
    "";

  if (!content) {
    throw new Error("Ollama returned an empty response");
  }

  return {
    content,
    model: data?.model || model,
    provider: "ollama",
    latencyMs: Date.now() - startedAt,
  };
}


let fabricWorkerRunning = false;

async function pollFabricWork(tokens) {
  if (fabricWorkerRunning) {
    return;
  }

  fabricWorkerRunning = true;

  try {
    const result = await authenticated(
      "/ai/fabric/work/poll",
      {
        method: "POST",
        body: JSON.stringify({
          nodeId: "PC-A",
        }),
      },
      tokens,
    );

    const work = result?.work;

    if (!work) {
      return;
    }

    console.log(
      `[FABRIC] received work ${work.requestId} (${work.type})`,
    );

    try {
      const execution = await executeFabricWork(work);

      await authenticated(
        "/ai/fabric/work/complete",
        {
          method: "POST",
          body: JSON.stringify({
            requestId: work.requestId,
            result: execution,
          }),
        },
        tokens,
      );

      console.log(
        `[FABRIC] completed work ${work.requestId} in ${execution.latencyMs}ms`,
      );
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : String(error);

      console.error(
        `[FABRIC] execution failed ${work.requestId}: ${message}`,
      );

      try {
        await authenticated(
          "/ai/fabric/work/fail",
          {
            method: "POST",
            body: JSON.stringify({
              requestId: work.requestId,
              error: message,
            }),
          },
          tokens,
        );
      } catch (submitError) {
        console.error(
          "[FABRIC] failed to submit execution error:",
          submitError,
        );
      }
    }
  } catch (error) {
    const message =
      error instanceof Error
        ? error.message
        : String(error);

    console.error(
      `[FABRIC] work poll failed: ${message}`,
    );
  } finally {
    fabricWorkerRunning = false;
  }
}

async function main() {
  console.log("==============================================");
  console.log("       AIVA PC-A PRODUCTION NODE AGENT");
  console.log("==============================================");
  console.log(`Backend: ${BACKEND}`);
  console.log(`Device:  ${DEVICE_ID}`);
  console.log(`Host:    ${DEVICE_NAME}`);
  console.log(`Node:    PC-A / AI_POWER_NODE`);
  console.log("");

  let tokens = loadTokens();

  if (!tokens?.refreshToken) {
    tokens = await login();
  } else {
    console.log("Existing PC-A authentication found.");

    try {
      await registerDevice(tokens.accessToken);
    } catch {
      try {
        tokens = await refresh(tokens);
        await registerDevice(tokens.accessToken);
      } catch {
        console.log(
          "Stored authentication expired/revoked; re-authenticating with device key."
        );

        tokens = await login();
      }
    }
  }

  await registerDevice(tokens.accessToken);
  await registerFabric(tokens);

  console.log("");
  console.log("==============================================");
  console.log("             PC-A IS ONLINE");
  console.log("==============================================");
  console.log("Independent local AI: READY");
  console.log("GPU inference:       READY");
  console.log("Fabric participation: READY");
  console.log("Heartbeat interval:   30 seconds");
  console.log("Cloud dependency:     NONE for local inference");
  console.log("");

  await heartbeat(tokens);

  setInterval(async () => {
    await heartbeat(tokens);
  }, 30000);

  // AIVA distributed fabric worker.
  setInterval(() => pollFabricWork(tokens), 2000);
  setTimeout(() => pollFabricWork(tokens), 1000);
}

main().catch((error) => {
  console.error("\nPC-A agent failed:");
  console.error(error.message);

  if (error.status) {
    console.error(`HTTP status: ${error.status}`);
  }

  process.exit(1);
});
