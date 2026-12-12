"use strict";

// Bake the deployment URL into the packaged desktop app.
// Usage: FRYDAY_URL=https://fryday.company.com npm run dist
const fs = require("node:fs");
const path = require("node:path");

const url = (process.env.FRYDAY_URL || "http://localhost:8080").trim().replace(/\/+$/, "");
if (!/^https?:\/\/[^\s]+$/i.test(url)) {
  console.error("FRYDAY_URL must be a valid http(s) URL.");
  process.exit(1);
}
fs.writeFileSync(path.join(__dirname, "..", "config.json"), JSON.stringify({ server_url: url }, null, 2) + "\n");
console.log(`Desktop app will connect to ${url}`);
