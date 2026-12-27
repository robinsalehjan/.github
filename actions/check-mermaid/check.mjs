import fs from "node:fs";
import path from "node:path";
import { Socket } from "node:net";
import { JSDOM } from "jsdom";
import MarkdownIt from "markdown-it";

// No scripts, resource loader or user-supplied HTML in the DOM.
const offline = () => { throw new Error("Network disabled during parsing"); };
globalThis.fetch = offline;
Socket.prototype.connect = offline;
globalThis.window = new JSDOM("<!doctype html>").window;
globalThis.document = window.document;
const { default: mermaid } = await import("mermaid");
mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
const markdown = new MarkdownIt("commonmark");
const root = fs.realpathSync(process.env.GITHUB_WORKSPACE);
const directory = process.env.DOCS_DIRECTORY;
if (!directory || path.isAbsolute(directory) || directory.split("/").includes("..")) {
  throw new Error("Invalid directory");
}
const start = path.resolve(root, directory);
if (fs.realpathSync(start) !== start) throw new Error("Symlink in path");

let count = 0;
let failed = 0;
async function walk(folder) {
  for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
    const file = path.join(folder, entry.name);
    if (entry.isSymbolicLink()) throw new Error("Symlink in documents");
    if (entry.isDirectory()) {
      if (entry.name !== ".git" && entry.name !== "node_modules") await walk(file);
      continue;
    }
    if (!entry.isFile() || !/\.(md|markdown)$/i.test(entry.name)) continue;
    for (const token of markdown.parse(fs.readFileSync(file, "utf8"), {})) {
      if (token.type !== "fence" || !/^mermaid(?:\s|$)/i.test(token.info.trim())) continue;
      count++;
      const [first, end] = token.map;
      const lines = token.content.split("\n").length - Number(token.content.endsWith("\n"));
      try {
        if (end - first < lines + 2 || !token.content.trim() || !await mermaid.parse(token.content)) {
          throw new Error("Invalid fence");
        }
      } catch {
        const name = path.relative(root, file).split(path.sep).map(encodeURIComponent).join("/");
        fs.writeSync(3, name + ":" + (first + 1) + " Invalid Mermaid block.\n");
        failed++;
      }
    }
  }
}
await walk(start);
fs.writeSync(3, "Parsed " + count + " Mermaid blocks. Invalid blocks: " + failed + ".\n");
if (failed) process.exitCode = 1;
