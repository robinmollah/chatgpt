import open from "open";
import {
    loginOpenAICodex,
    getOAuthApiKey,
    getModel,
    complete,
} from "@mariozechner/pi-ai";
import fs from "fs";
import path from "path";
import os from "os";

const CONFIG_DIR = path.join(os.homedir(), ".chatgpt-cli");
const CREDS_FILE = path.join(CONFIG_DIR, "auth.json");
const HISTORY_FILE = path.join(CONFIG_DIR, "history.json");

/**
 * Opens a URL in the default browser for authentication.
 */
async function openUrl(authInfo) {
    const url = typeof authInfo === "string" ? authInfo : authInfo?.url;
    if (!url || typeof url !== "string") return;

    console.log("\n🌐 Opening browser for authentication...");
    console.log(`🔗 If it doesn't open automatically, please visit: ${url}\n`);

    try {
        await open(url);
    } catch {
        console.log("Could not open browser. Please visit the URL manually:", url);
    }
}

/**
 * Ensures the configuration directory exists.
 */
function ensureConfigDir() {
    if (!fs.existsSync(CONFIG_DIR)) {
        fs.mkdirSync(CONFIG_DIR, { recursive: true });
    }
}

/**
 * Loads credentials from the auth file.
 */
function loadAuth() {
    if (fs.existsSync(CREDS_FILE)) {
        try {
            return JSON.parse(fs.readFileSync(CREDS_FILE, "utf-8"));
        } catch (e) {
            console.error("Error reading credentials file, starting fresh.");
        }
    }
    return {};
}

/**
 * Saves credentials to the auth file.
 */
function saveAuth(auth) {
    fs.writeFileSync(CREDS_FILE, JSON.stringify(auth, null, 2));
}

/**
 * Handles authentication, including login and token refreshing.
 */
async function getAuthenticatedClient(auth) {
    if (!auth["openai-codex"]) {
        const creds = await loginOpenAICodex({
            onAuth: openUrl,
            onPrompt: (msg) => console.log(msg?.message ?? msg),
            onProgress: (msg) => console.log(msg),
        });

        auth["openai-codex"] = { type: "oauth", ...creds };
        saveAuth(auth);
    }

    const oauth = await getOAuthApiKey("openai-codex", auth);
    if (!oauth) throw new Error("Not logged in to openai-codex");

    // Save refreshed credentials                                                                                                                                     
    auth["openai-codex"] = { type: "oauth", ...oauth.newCredentials };
    saveAuth(auth);

    return oauth.apiKey;
}

/**
 * Parses CLI arguments.
 */
function parseArgs(args) {
    let prompt = "Hello! What is the capital of France?";
    let hasPrompt = false;
    let filePath = null;
    let continueSession = false;
    let disableHistory = false;

    for (let i = 0; i < args.length; i++) {
        const arg = args[i];
        if (arg === "-c" || arg === "--continue") {
            continueSession = true;
        } else if (arg === "--no-history") {
            disableHistory = true;
        } else if (arg === "-f" || arg === "--file") {
            if (i + 1 < args.length) {
                filePath = args[i + 1];
                i++;
            }
        } else if (!arg.startsWith("-") && !hasPrompt) {
            prompt = arg;
            hasPrompt = true;
        }
    }

    return { prompt, filePath, continueSession, disableHistory };
}

/**
 * Prepares the user content, including file data if provided.
 */
function prepareUserContent(prompt, filePath) {
    const userContent = [];

    if (filePath) {
        if (!fs.existsSync(filePath)) {
            console.error(`Error: File not found at ${filePath}`);
            process.exit(1);
        }

        const ext = path.extname(filePath).toLowerCase();
        const imageExtensions = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        };

        if (imageExtensions[ext]) {
            const base64 = fs.readFileSync(filePath).toString("base64");
            userContent.push({
                type: "image",
                data: base64,
                mimeType: imageExtensions[ext],
            });
        } else {
            const text = fs.readFileSync(filePath, "utf-8");
            userContent.push({ type: "text", text: `File: ${filePath}\n\n${text}` });
        }
    }

    userContent.push({ type: "text", text: prompt });
    return userContent;
}

/**
 * Loads history from the history file if continuing a session.
 */
function loadHistory(continueSession, disableHistory) {
    if (!disableHistory && continueSession && fs.existsSync(HISTORY_FILE)) {
        try {
            return JSON.parse(fs.readFileSync(HISTORY_FILE, "utf-8"));
        } catch (e) {
            console.error("Warning: Could not read history file, starting fresh.");
        }
    }
    return [];
}

/**
 * Saves messages to the history file.
 */
function saveHistory(messages, disableHistory) {
    if (disableHistory) return;
    fs.writeFileSync(HISTORY_FILE, JSON.stringify(messages, null, 2));
}

async function main() {
    ensureConfigDir();
    const auth = loadAuth();

    try {
        const apiKey = await getAuthenticatedClient(auth);
        const { prompt, filePath, continueSession, disableHistory } = parseArgs(process.argv.slice(2));
        const userContent = prepareUserContent(prompt, filePath);
        const messages = loadHistory(continueSession, disableHistory);

        messages.push({ role: "user", content: userContent });

        const model = getModel("openai-codex", "gpt-5.3-codex");
        const response = await complete(
            model,
            {
                systemPrompt: "You are a helpful AI assistant.",
                messages: messages,
            },
            { apiKey }
        );

        if (response.error) {
            console.error("Error from AI:", response.error);
            return;
        }

        // Save history and display response                                                                                                                            
        messages.push({ role: "assistant", content: response.content });
        saveHistory(messages, disableHistory);

        for (const block of response.content) {
            if (block.type === "text") {
                console.log(block.text);
            }
        }
    } catch (error) {
        console.error("Application error:", error.message);
        process.exit(1);
    }
}

main().catch(console.error);
