// Merge already-mapped Istanbul coverage-final files (e.g. main E2E + boot E2E).
// Matching is by exact source location metadata (not by array index and not by
// Istanbul's containing-range heuristic), so partial V8 block granularity in a
// separate run cannot falsely mark unrelated branches as covered.
// Usage: node scripts/qa/merge_coverage_final.mjs <outDir> <final1.json> [final2.json ...]
import {createRequire} from 'node:module';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const repo = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const require = createRequire(join(repo, '.local', 'qa', 'node-lib', 'noop.js'));
const {createCoverageMap} = require('istanbul-lib-coverage');

const [outDirArg, ...inputArgs] = process.argv.slice(2);
if (!outDirArg || inputArgs.length === 0) {
  process.stderr.write('usage: node merge_coverage_final.mjs <outDir> <final1.json> [final2.json ...]\n');
  process.exit(2);
}
const outDir = resolve(outDirArg);
function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((k) => [k, canonical(value[k])]));
  }
  return value;
}
function mergeMap(targetMap, targetHits, sourceMap, sourceHits, mergeValue) {
  for (const [id, meta] of Object.entries(sourceMap || {})) {
    const key = JSON.stringify(canonical(meta));
    const hits = sourceHits?.[id];
    if (!targetMap.has(key)) {
      targetMap.set(key, {meta, hits: mergeValue(undefined, hits)});
    } else {
      const current = targetMap.get(key);
      current.hits = mergeValue(current.hits, hits);
    }
  }
}
const sum = (a, b) => (Number(a) || 0) + (Number(b) || 0);
const sumBranch = (a, b) => {
  if (!Array.isArray(a)) return Array.isArray(b) ? [...b] : [];
  if (!Array.isArray(b)) return [...a];
  const out = [];
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) out.push((Number(a[i]) || 0) + (Number(b[i]) || 0));
  return out;
};
const files = new Map();
for (const input of inputArgs) {
  const data = JSON.parse(await readFile(resolve(input), 'utf8'));
  for (const [file, cov] of Object.entries(data)) {
    let target = files.get(file);
    if (!target) {
      target = {
        statementMap: new Map(), s: new Map(),
        fnMap: new Map(), f: new Map(),
        branchMap: new Map(), b: new Map(),
      };
      files.set(file, target);
    }
    mergeMap(target.statementMap, target.s, cov.statementMap, cov.s, sum);
    mergeMap(target.fnMap, target.f, cov.fnMap, cov.f, sum);
    mergeMap(target.branchMap, target.b, cov.branchMap, cov.b, sumBranch);
  }
}
const merged = {};
for (const [file, data] of files) {
  const statementMap = {};
  const s = {};
  let i = 0;
  for (const {meta, hits} of data.statementMap.values()) {
    statementMap[i] = meta;
    s[i] = hits;
    i += 1;
  }
  const fnMap = {};
  const f = {};
  i = 0;
  for (const {meta, hits} of data.fnMap.values()) {
    fnMap[i] = meta;
    f[i] = hits;
    i += 1;
  }
  const branchMap = {};
  const b = {};
  i = 0;
  for (const {meta, hits} of data.branchMap.values()) {
    branchMap[i] = meta;
    b[i] = hits;
    i += 1;
  }
  merged[file] = {path: file, statementMap, s, fnMap, f, branchMap, b};
}

await mkdir(outDir, {recursive: true});
await writeFile(join(outDir, 'coverage-final.json'), JSON.stringify(merged, null, 2));
const map = createCoverageMap(merged);
const summaryFiles = map.files().filter((f) => /\.(tsx?|ts)$/.test(f)).sort();
const rows = [];
const totals = {lines: 0, linesCovered: 0, branches: 0, branchesCovered: 0, functions: 0, functionsCovered: 0, statements: 0, statementsCovered: 0};
for (const file of summaryFiles) {
  const summary = map.fileCoverageFor(file).toSummary();
  rows.push({
    file: file.replaceAll('\\', '/'),
    lines: {total: summary.lines.total, covered: summary.lines.covered},
    branches: {total: summary.branches.total, covered: summary.branches.covered},
    functions: {total: summary.functions.total, covered: summary.functions.covered},
    statements: {total: summary.statements.total, covered: summary.statements.covered},
  });
  for (const kind of ['lines', 'branches', 'functions', 'statements']) {
    totals[kind] += summary[kind].total;
    totals[`${kind}Covered`] += summary[kind].covered;
  }
}
const pct = (covered, total) => total ? `${(covered / total * 100).toFixed(2)} % (${covered}/${total})` : 'n/a';
const text = [
  'Renderer coverage (merged coverage-final, exact location merge)',
  `inputs: ${inputArgs.length}`,
  `statements: ${pct(totals.statementsCovered, totals.statements)}`,
  `lines: ${pct(totals.linesCovered, totals.lines)}`,
  `branches: ${pct(totals.branchesCovered, totals.branches)}`,
  `functions: ${pct(totals.functionsCovered, totals.functions)}`,
  '',
  ...rows.map((r) => `${r.file} | L ${r.lines.covered}/${r.lines.total} | B ${r.branches.covered}/${r.branches.total} | F ${r.functions.covered}/${r.functions.total}`),
].join('\n');
await writeFile(join(outDir, 'summary.txt'), text);
process.stdout.write(text + '\n');
