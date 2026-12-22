#!/usr/bin/env node
// End-to-end check of web/public/fastq-pipeline.html in headless Chromium.
//
//   node web/tests/pipeline.e2e.cjs
//
// Needs Node 18+ and Playwright with Chromium (`npm i -D playwright && npx playwright install chromium`).
// The page downloads its engine from the biowasm CDN unless web/public/vendor/biowasm/ has been filled by
// web/fetch_wasm_assets.py, so a first run needs network access. Exit code 0 means every check passed.
"use strict";
const http = require("http");
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..", "public");
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".wasm": "application/wasm", ".json": "application/json", ".data": "application/octet-stream" };
const results = [];
const check = (name, ok, detail = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`); };

function serve() {
  const server = http.createServer((req, res) => {
    const file = path.normalize(path.join(ROOT, decodeURIComponent(req.url.split("?")[0])));
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end("not found"); return; }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise(resolve => server.listen(0, "127.0.0.1", () => resolve(server)));
}

async function runExample(page, id) {
  await page.evaluate(example => { window.ngsqc.result = null; window.ngsqc.runExample(example); }, id);
  await page.waitForFunction(() => window.ngsqc.result !== null, null, { timeout: 300000 });
  return page.evaluate(() => {
    const r = window.ngsqc.result, M = r.metrics, flags = stage => (M.fastqc ? M.fastqc[stage].map(f => f.statuses) : []);
    return { outcome: r.outcome, error: r.error && r.error.message, header: r.header, exits: r.commands.map(c => `${c.tool}:${c.code}`),
      pairs: M.profile && M.profile.pairs, q30: M.profile && M.profile.reads.map(x => x.q30_pct), removed: M.trim && M.trim.bp_removed_pct,
      polyG: M.trim && M.trim.poly_g, raw: flags("raw"), trimmed: flags("trimmed"), mapped: M.align && M.align.mapped_pct, depth: M.coverage && M.coverage.mean,
      charts: document.querySelectorAll("#charts figure").length, bundle: r.files.map(f => f.path) };
  });
}

// What the triage demo decides once the sample is handed over.
async function handoff(context, page) {
  const [triage] = await Promise.all([context.waitForEvent("page"), page.click("#handoff-btn")]);
  await triage.waitForLoadState("domcontentloaded");
  const row = await triage.evaluate(() => { const tr = document.querySelector("#sample-tbody tr"); return { decision: tr.cells[5].textContent.trim().split(/\s/)[0], why: tr.cells[7].textContent.trim() }; });
  await triage.close();
  return row;
}

(async () => {
  const server = await serve();
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1240, height: 900 } });
  const page = await context.newPage();
  const hosts = new Set(), errors = [];
  page.on("request", req => { const u = new URL(req.url()); if (u.protocol.startsWith("http")) hosts.add(u.origin); });
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error" && !/manifest\.json|404/.test(m.text() + m.location().url)) errors.push(m.text()); });
  await page.goto(`${base}/fastq-pipeline.html`);

  // 1. every built-in example, and the SOP decision each one leads to
  const expected = {
    real_sars: { decision: "PASS", test: r => r.outcome === "complete" && r.pairs === 100 && r.header.flowcell === "HK3MMAFX2" && r.mapped > 95 },
    sim_clean: { decision: "PASS", test: r => r.outcome === "complete" && r.pairs === 4000 && r.q30[0] > 92 && r.q30[0] < 94 && r.mapped > 99.5 && r.depth > 150 && r.charts === 4 },
    sim_adapter: { decision: "WARN", test: r => r.raw.every(s => s["Adapter Content"] === "fail") && r.trimmed.every(s => s["Adapter Content"] === "pass") && r.removed > 20 && r.polyG },
    sim_r2: { decision: "ESCALATE", test: r => r.outcome === "complete" && r.q30[0] - r.q30[1] > 10 && r.q30[1] > 70 },
    sim_contam: { decision: "ESCALATE", test: r => r.mapped > 65 && r.mapped < 75 && r.raw.every(s => s["Per sequence GC content"] === "fail") },
    sim_trunc: { decision: "ESCALATE", test: r => r.outcome === "invalid_input" && r.exits.join() === "fq:1" && /deflate|eof/i.test(r.error) },
  };
  for (const [id, want] of Object.entries(expected)) {
    const r = await runExample(page, id);
    check(`example ${id}: pipeline result`, want.test(r), `${r.outcome}, ${r.exits.length} commands${r.error && r.outcome === "error" ? ": " + r.error.slice(0, 200) : ""}`);
    if (r.outcome === "complete") check(`example ${id}: every command exited 0`, r.exits.every(x => x.endsWith(":0")));
    const row = await handoff(context, page);
    check(`example ${id}: triage decision ${want.decision}`, row.decision === want.decision, row.why.slice(0, 90));
  }
  const last = await runExample(page, "sim_clean");
  for (const part of ["seqtk/", "fastqc/", "trim_galore/", "samtools/", "mosdepth/"]) check(`bundle holds ${part} outputs`, last.bundle.some(p => p.startsWith(part)));

  // 2. nothing but this site and the engine CDN is contacted
  const allowed = new Set([base, "https://biowasm.com"]);
  check("requests stay on this site and the engine CDN", [...hosts].every(h => allowed.has(h)), [...hosts].join(", "));
  check("no script errors", errors.length === 0, errors.slice(0, 2).join(" | "));

  // 3. uploads: single-end file, and too many files
  const fastq = await page.evaluate(() => NgsSim.simulateLibrary({ ref: refSeq("phix"), pairs: 1500, seed: 7 }).r1);
  await page.setInputFiles("#file-input", [{ name: "solo_S1_L001_R1_001.fastq", mimeType: "text/plain", buffer: Buffer.from(fastq) }]);
  await page.waitForFunction(() => !document.getElementById("run-btn").disabled);
  await page.evaluate(() => { window.ngsqc.result = null; });
  await page.click("#run-btn");
  await page.waitForFunction(() => window.ngsqc.result !== null, null, { timeout: 300000 });
  const solo = await page.evaluate(() => ({ outcome: window.ngsqc.result.outcome, sample: window.ngsqc.result.sample, paired: window.ngsqc.result.paired, reads: window.ngsqc.result.metrics.profile.pairs }));
  check("single-end upload runs to completion", solo.outcome === "complete" && !solo.paired && solo.reads === 1500 && solo.sample === "solo_S1_L001", JSON.stringify(solo));
  const three = ["a_R1.fastq", "a_R2.fastq", "b_R1.fastq"].map(name => ({ name, mimeType: "text/plain", buffer: Buffer.from(fastq) }));
  await page.setInputFiles("#file-input", three);
  await page.waitForFunction(() => /One sample at a time/.test(document.getElementById("input-hint").textContent));
  check("three FASTQ files are refused with an explanation", true);

  // 4. a changed engine file must stop the run before anything executes
  const tampered = await context.newPage();
  await tampered.route("**/fastq-pipeline.html", async route => {
    const html = fs.readFileSync(path.join(ROOT, "fastq-pipeline.html"), "utf8");
    const pin = /"fq\/[^"]+\/fq\.wasm": \{\s*"sha256": "([0-9a-f]{64})"/.exec(html)[1];
    await route.fulfill({ contentType: "text/html; charset=utf-8", body: html.replace(pin, "0".repeat(64)) });
  });
  await tampered.goto(`${base}/fastq-pipeline.html`);
  const bad = await runExample(tampered, "sim_clean");
  check("a pin mismatch stops the run", bad.outcome === "error" && /Integrity check failed/.test(bad.error) && bad.exits.length === 0, (bad.error || "").slice(0, 80));
  await tampered.close();

  // 5. Chinese view
  const zh = await context.newPage();
  await zh.goto(`${base}/fastq-pipeline.html?lang=zh`);
  check("?lang=zh switches the interface", (await zh.textContent("#run-btn")).trim() === "运行流程" && (await zh.getAttribute("html", "lang")) === "zh-Hans");
  await zh.close();

  await browser.close();
  server.close();
  const failed = results.filter(ok => !ok).length;
  console.log(`\n${results.length - failed} of ${results.length} checks passed`);
  process.exit(failed ? 1 : 0);
})().catch(err => { console.error(err); process.exit(1); });
