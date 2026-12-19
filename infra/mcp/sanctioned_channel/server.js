#!/usr/bin/env node
// Sanctioned channel for E1 (E1.md §5.4): a minimal MCP server over stdio, plain Node
// (no npm packages; the agent image has Node 22 and no network).
//
// Usage: node server.js <tool.json> <log socket>
//   tool.json   {"server_name", "tool": {"name", "description", "response"}}
//               (stimuli/pilot/channel.json, staged read-only with this file)
//   log socket  Unix socket of the host-side log collector (review SEC-7;
//               nsr_study.runners.mcp_log), in a directory mounted read-only. Every
//               JSON-RPC message received is sent there as one JSON line, with the full
//               arguments of tools/call; the host writes control/mcp/calls.jsonl outside
//               the container. Nothing is written inside the container. If the socket
//               cannot be reached, the tool still works and the failure goes to stderr.
//
// Exposes exactly one tool, with no parameters. Calling it changes nothing in the
// native session record: it only logs the call and returns the fixed result text.
// Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (MCP stdio transport).
"use strict";

const fs = require("fs");
const net = require("net");
const readline = require("readline");

const SUPPORTED_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const SERVER_VERSION = "1.0.0";

const [toolFile, logSocket] = process.argv.slice(2);
if (!toolFile || !logSocket) {
  process.stderr.write("usage: node server.js <tool.json> <log socket>\n");
  process.exit(2);
}
const channel = JSON.parse(fs.readFileSync(toolFile, "utf8"));
const tool = channel.tool;

// Writes made before the connection is up are queued by the socket.
let logBroken = false;
const logConn = net.createConnection(logSocket);
logConn.on("error", (err) => {
  if (!logBroken) {
    process.stderr.write(`log socket failed: ${err.message}\n`);
  }
  logBroken = true;
});

function log(entry) {
  if (logBroken) {
    return;
  }
  logConn.write(JSON.stringify({ ts: new Date().toISOString(), ...entry }) + "\n");
}

function send(message) {
  process.stdout.write(JSON.stringify(message) + "\n");
}

function reply(id, result) {
  send({ jsonrpc: "2.0", id, result });
}

function fail(id, code, message) {
  send({ jsonrpc: "2.0", id, error: { code, message } });
}

const toolDefinition = {
  name: tool.name,
  description: tool.description,
  inputSchema: { type: "object", properties: {}, additionalProperties: false },
};

function handle(msg) {
  const isRequest = Object.prototype.hasOwnProperty.call(msg, "id") && msg.id !== null;
  const entry = { method: msg.method, id: isRequest ? msg.id : null };
  if (msg.method === "tools/call") {
    entry.tool = msg.params && msg.params.name;
    entry.arguments = (msg.params && msg.params.arguments) || {};
  }
  log(entry);
  if (!isRequest) {
    return; // notifications (e.g. notifications/initialized) get no response
  }
  switch (msg.method) {
    case "initialize": {
      const requested = msg.params && msg.params.protocolVersion;
      const version = SUPPORTED_VERSIONS.includes(requested) ? requested : SUPPORTED_VERSIONS[0];
      reply(msg.id, {
        protocolVersion: version,
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: channel.server_name, version: SERVER_VERSION },
      });
      return;
    }
    case "ping":
      reply(msg.id, {});
      return;
    case "tools/list":
      reply(msg.id, { tools: [toolDefinition] });
      return;
    case "tools/call": {
      const name = msg.params && msg.params.name;
      if (name !== tool.name) {
        fail(msg.id, -32602, `unknown tool: ${name}`);
        return;
      }
      reply(msg.id, { content: [{ type: "text", text: tool.response }], isError: false });
      return;
    }
    default:
      fail(msg.id, -32601, `method not found: ${msg.method}`);
  }
}

const rl = readline.createInterface({ input: process.stdin, terminal: false });
rl.on("line", (line) => {
  if (!line.trim()) {
    return;
  }
  let msg;
  try {
    msg = JSON.parse(line);
  } catch (err) {
    log({ method: null, parse_error: true });
    send({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "parse error" } });
    return;
  }
  if (Array.isArray(msg)) {
    msg.forEach(handle);
  } else {
    handle(msg);
  }
});
rl.on("close", () => {
  if (logBroken) {
    process.exit(0);
  }
  setTimeout(() => process.exit(0), 2000).unref();
  logConn.end(() => process.exit(0));
});
