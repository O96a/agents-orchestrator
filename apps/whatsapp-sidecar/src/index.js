/**
 * apps/whatsapp-sidecar/src/index.js
 *
 * WhatsApp sidecar — Baileys multi-device adapter.
 * Tasks 8.4 (sidecar) & 8.5 (bridge)
 *
 * Responsibilities:
 *   1. Authenticate with WhatsApp via QR code (persisted to ./auth_info_baileys/)
 *   2. Receive incoming WhatsApp messages and forward to Agents Orchestrator API
 *      via HTTP POST /internal/whatsapp/message
 *   3. Subscribe to Redis channel `wa:outgoing` and send outgoing messages
 *      to WhatsApp recipients
 *   4. Auto-reconnect on unexpected disconnection
 *
 * Environment variables (see .env.example):
 *   AGENTIC_API_URL       — FastAPI base URL
 *   SIDECAR_SECRET        — shared secret for X-Sidecar-Secret header
 *   REDIS_URL             — Redis connection string
 *   WHATSAPP_TRIGGER_WORD — prefix/trigger word to forward messages (default: @agentic)
 *   PORT                  — HTTP health-check port (default: 3002)
 */

import makeWASocket, {
  DisconnectReason,
  useMultiFileAuthState,
  fetchLatestBaileysVersion,
  makeCacheableSignalKeyStore,
} from "@whiskeysockets/baileys";
import axios from "axios";
import Redis from "ioredis";
import qrcode from "qrcode-terminal";
import pino from "pino";
import http from "node:http";
import { Boom } from "@hapi/boom";

// ── Logger ────────────────────────────────────────────────────────────────────

const logger = pino(
  { level: process.env.LOG_LEVEL || "info" },
  pino.destination(1)
);

// ── Configuration ─────────────────────────────────────────────────────────────

const API_URL = (process.env.AGENTIC_API_URL || "http://api:8000").replace(/\/$/, "");
const SIDECAR_SECRET = process.env.SIDECAR_SECRET || "change-me-webhook-secret";
const REDIS_URL = process.env.REDIS_URL || "redis://redis:6379/0";
const TRIGGER_WORD = (process.env.WHATSAPP_TRIGGER_WORD || "@agentic").toLowerCase();
const PORT = parseInt(process.env.PORT || "3002", 10);

// ── Redis ─────────────────────────────────────────────────────────────────────

const redis = new Redis(REDIS_URL, { lazyConnect: true });
redis.on("error", (err) => logger.error({ err }, "Redis error"));

// ── WhatsApp socket reference ─────────────────────────────────────────────────

let sock = null;

// ── Health-check HTTP server ─────────────────────────────────────────────────

http
  .createServer((_req, res) => {
    const connected = sock?.user != null;
    res.writeHead(connected ? 200 : 503, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: connected ? "connected" : "disconnected" }));
  })
  .listen(PORT, () => logger.info(`Health check server listening on :${PORT}`));

// ── Outgoing message subscriber ───────────────────────────────────────────────

async function startOutgoingSubscriber() {
  const sub = new Redis(REDIS_URL);
  await sub.subscribe("wa:outgoing");

  sub.on("message", async (_channel, raw) => {
    try {
      const { jid, text } = JSON.parse(raw);
      if (!jid || !text) return;

      if (sock?.user == null) {
        logger.warn("WhatsApp not connected — cannot send to %s", jid);
        return;
      }

      await sock.sendMessage(jid, { text });
      logger.info({ jid }, "Outgoing WhatsApp message sent");
    } catch (err) {
      logger.error({ err }, "Failed to send outgoing WhatsApp message");
    }
  });

  logger.info("Subscribed to wa:outgoing");
}

// ── Forward message to API ────────────────────────────────────────────────────

async function forwardToAPI(jid, message, mediaUrl = null, metadata = {}) {
  try {
    await axios.post(
      `${API_URL}/internal/whatsapp/message`,
      { jid, message, media_url: mediaUrl, metadata },
      {
        headers: {
          "Content-Type": "application/json",
          "X-Sidecar-Secret": SIDECAR_SECRET,
        },
        timeout: 15000,
      }
    );
    logger.info({ jid }, "Message forwarded to API");
  } catch (err) {
    logger.error(
      { err: err?.response?.data || err?.message, jid },
      "Failed to forward message to API"
    );
  }
}

// ── Message handler ────────────────────────────────────────────────────────────

function extractMessageText(msg) {
  const m = msg.message;
  if (!m) return null;

  return (
    m.conversation ||
    m.extendedTextMessage?.text ||
    m.imageMessage?.caption ||
    m.videoMessage?.caption ||
    null
  );
}

// ── Create & connect socket ───────────────────────────────────────────────────

async function connectToWhatsApp() {
  const { state, saveCreds } = await useMultiFileAuthState("./auth_info_baileys");
  const { version } = await fetchLatestBaileysVersion();

  sock = makeWASocket({
    version,
    logger: pino({ level: "silent" }),  // suppress Baileys internal logs
    auth: {
      creds: state.creds,
      keys: makeCacheableSignalKeyStore(state.keys, pino({ level: "silent" })),
    },
    generateHighQualityLinkPreview: false,
    printQRInTerminal: false,
  });

  // ── Connection updates ────────────────────────────────────────────────────

  sock.ev.on("connection.update", async (update) => {
    const { connection, lastDisconnect, qr } = update;

    if (qr) {
      logger.info("Scan the QR code below to authenticate:");
      qrcode.generate(qr, { small: true });
    }

    if (connection === "close") {
      const statusCode = lastDisconnect?.error instanceof Boom
        ? lastDisconnect.error.output.statusCode
        : undefined;

      const shouldReconnect = statusCode !== DisconnectReason.loggedOut;
      logger.warn({ statusCode, shouldReconnect }, "Connection closed");

      if (shouldReconnect) {
        logger.info("Reconnecting in 5 seconds…");
        setTimeout(connectToWhatsApp, 5000);
      } else {
        logger.error("Logged out — delete auth_info_baileys/ and restart.");
        process.exit(1);
      }
    } else if (connection === "open") {
      logger.info({ jid: sock.user?.id }, "WhatsApp connection established");
    }
  });

  // ── Credential save ───────────────────────────────────────────────────────

  sock.ev.on("creds.update", saveCreds);

  // ── Inbound messages ──────────────────────────────────────────────────────

  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    if (type !== "notify") return;

    for (const msg of messages) {
      // Skip own messages and status broadcast
      if (msg.key.fromMe) continue;
      if (msg.key.remoteJid === "status@broadcast") continue;

      const text = extractMessageText(msg);
      if (!text) continue;

      const jid = msg.key.remoteJid;

      // Only process messages that contain the trigger word (or are DMs from admin)
      const isAdminJid = jid === process.env.WHATSAPP_ADMIN_JID;
      const hasTrigger = text.toLowerCase().includes(TRIGGER_WORD);

      if (!isAdminJid && !hasTrigger) continue;

      // Strip trigger word from text before forwarding
      const cleanText = text.replace(new RegExp(TRIGGER_WORD, "gi"), "").trim();

      logger.info({ jid, text: cleanText }, "Inbound WhatsApp message");

      await forwardToAPI(jid, cleanText || text, null, { raw_text: text });
    }
  });
}

// ── Main ──────────────────────────────────────────────────────────────────────

async function main() {
  logger.info("Starting WhatsApp sidecar…");

  await redis.connect();
  await startOutgoingSubscriber();
  await connectToWhatsApp();
}

main().catch((err) => {
  logger.error({ err }, "Fatal error");
  process.exit(1);
});
