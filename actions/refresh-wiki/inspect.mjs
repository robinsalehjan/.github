// Use the same parser, claim resolver and link semantics as the pinned CLI.
// Run without credentials. Send only decisions, counts and page locations back.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";

const [dist, operation] = process.argv.slice(2);
const load = (file) => import(pathToFileURL(path.join(dist, file)));
const { OpenWikiIgnore } = await load("agent/openwiki-ignore.js");
const input = JSON.parse(fs.readFileSync(0, "utf8"));

function policy(text) {
  const parsed = OpenWikiIgnore.parse(text);
  if (parsed.patterns.length !== parsed.rules.length ||
      parsed.patterns.some(pattern => /[\[\]{}]/.test(pattern))) {
    throw new Error("Unsupported exclusion");
  }
  return parsed;
}

function filter() {
  const previous = policy(input.previous);
  const current = policy(input.current);
  if ((previous.isActive && !current.isActive) || input.wiki.some(name => current.ignores(name))) {
    throw new Error("Wiki conflicts with exclusions");
  }
  // Never restore a historical blob hidden by either revision.
  return {
    old: input.old.filter(name => !current.ignores(name) && !previous.ignores(name)),
    new: input.new.filter(name => !current.ignores(name)),
  };
}

// Present only known files from the projected tree. OpenWiki normally stamps
// errors in place. Capture the location instead and leave the tree untouched.
async function links(root, files) {
  const { validateWikiInternalLinks } = await load("agent/wiki-link-validator.js");
  const allowed = new Set(files.map(name => "/" + name));
  const directories = new Map();
  const aliases = new Map();
  for (const file of allowed) {
    let name = file;
    // The finalizer skips index and log pages. Include their links as well.
    if (file.startsWith("/openwiki/") && /\/(index|log)\.md$/.test(file)) {
      name = file + ".check.md";
      while (allowed.has(name)) name += ".check.md";
      aliases.set(name, file);
    }
    while (name !== "/") {
      const dir = path.posix.dirname(name);
      if (!directories.has(dir)) directories.set(dir, new Map());
      directories.get(dir).set(name, { path: name, is_dir: !allowed.has(name) && !aliases.has(name) });
      name = dir;
    }
  }
  const failures = [];
  const backend = {
    async ls(dir) {
      return directories.has(dir) ? { files: [...directories.get(dir).values()] } : { error: "Missing" };
    },
    async readRaw(name) {
      const file = aliases.get(name) ?? name;
      if (!allowed.has(file)) return { error: "Missing" };
      const content = /\.md$/i.test(file) ? fs.readFileSync(path.join(root, file), "utf8") : "";
      return { data: { content } };
    },
    async edit(name, original, stamped) {
      const line = stamped.split("\n").findIndex(s => s.includes("<!-- openwiki: broken internal link"));
      if (line >= 0) failures.push([(aliases.get(name) ?? name).slice(1), line + 1]);
      return {};
    },
  };
  const report = await validateWikiInternalLinks(backend, "repository");
  return { broken: report.issuesFound, failures };
}

async function inspect() {
  const root = process.cwd();
  const { prepareClaimsRuntime } = await load("claims/brains/code/runtime.js");
  const { readRepositoryPageManifest } = await load("generation/page-manifest.js");
  const ignore = await OpenWikiIgnore.load(root);
  const { issues } = await prepareClaimsRuntime("update", "repository", root, ignore);
  const { pages } = await readRepositoryPageManifest(root);
  const files = new Set(input.files);
  const result = {
    stale: issues.filter(i => i.kind === "stale").length,
    unresolved: issues.filter(i => i.kind === "unresolved").length,
    inconsistent: 0,
  };
  const versions = new Map();
  for (const [page, entry] of Object.entries(pages)) {
    versions.set(page.slice(1), entry.pageVersion);
  }
  for (const file of files) {
    if (!file.startsWith("openwiki/.claims/")) continue;
    const page = file.replace("/.claims/", "/").replace(/\.json$/, ".md");
    const sidecar = JSON.parse(fs.readFileSync(file, "utf8"));
    if (versions.has(page) && versions.get(page) !== sidecar.pageVersion) result.inconsistent++;
    versions.set(page, sidecar.pageVersion);
  }
  for (const [page, version] of versions) {
    if (!page.startsWith("openwiki/") || !page.endsWith(".md") || !files.has(page) ||
        "sha256:" + createHash("sha256").update(fs.readFileSync(page)).digest("hex") !== version) {
      result.inconsistent++;
    }
  }
  return { ...result, ...await links(root, input.files) };
}

if (operation === "filter") process.stdout.write(JSON.stringify(filter()));
else if (operation === "inspect") process.stdout.write(JSON.stringify(await inspect()));
else if (operation === "graph") {
  const { buildGraph } = await load("visualize/graph.js");
  process.stdout.write(JSON.stringify(await buildGraph(path.resolve("openwiki"))));
} else throw new Error("Unknown inspection");
