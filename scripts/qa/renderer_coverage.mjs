// Convert Playwright Electron JSCoverage (V8) for the built renderer bundle into
// Istanbul coverage mapped through the Vite source map.
import {createRequire} from 'node:module';
import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {basename, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const repo = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const require = createRequire(join(repo, '.local', 'qa', 'node-lib', 'noop.js'));
const v8ToIstanbul = require('v8-to-istanbul');
const {createCoverageMap} = require('istanbul-lib-coverage');

const rawPath = resolve(process.argv[2] || '');
const outDir = resolve(process.argv[3] || join(repo, '.local', 'qa', 'renderer-coverage'));
const distDir = resolve(process.argv[4] || join(repo, 'apps', 'desktop', 'dist'));
if (!process.argv[2]) {
  process.stderr.write('usage: node renderer_coverage.mjs <v8-coverage.json> [outDir] [distDir]\n');
  process.exit(2);
}
const raw = JSON.parse(await readFile(rawPath, 'utf8'));
const combined = {};
const converted = [];
for (const entry of raw) {
  if (typeof entry.url !== 'string' || !entry.url.startsWith('app://studio/assets/')) continue;
  const name = basename(entry.url.split('?')[0]);
  if (!name.endsWith('.js')) continue;
  const localPath = join(distDir, 'assets', name);
  let converter;
  try {
    converter = v8ToIstanbul(localPath, 0);
    await converter.load();
    converter.applyCoverage(entry.functions);
  } catch (err) {
    converted.push({url: entry.url, error: String(err?.message || err)});
    continue;
  }
  const part = converter.toIstanbul();
  for (const [path, coverage] of Object.entries(part)) {
    if (!combined[path]) combined[path] = coverage;
    else {
      // Merge by concatenating statement/branch/function maps for the same source.
      const offset = Object.keys(combined[path].statementMap).length;
      for (const [key, value] of Object.entries(coverage.statementMap)) {
        combined[path].statementMap[String(Number(key) + offset)] = value;
        combined[path].s[String(Number(key) + offset)] = coverage.s[key] || 0;
      }
      for (const [key, value] of Object.entries(coverage.fnMap)) {
        combined[path].fnMap[`m${key}`] = value;
        combined[path].f[`m${key}`] = coverage.f[key] || 0;
      }
      for (const [key, value] of Object.entries(coverage.branchMap)) {
        combined[path].branchMap[`m${key}`] = value;
        combined[path].b[`m${key}`] = coverage.b[key] || [0];
      }
    }
  }
  converted.push({url: entry.url, sources: Object.keys(part).length});
}
const map = createCoverageMap(combined);
await mkdir(outDir, {recursive: true});
const final = map.toJSON();
await writeFile(join(outDir, 'coverage-final.json'), JSON.stringify(final, null, 2));
const files = map.files().filter((f) => /\.(tsx?|ts)$/.test(f)).sort();
const rows = [];
let totals = {lines: 0, linesCovered: 0, branches: 0, branchesCovered: 0, functions: 0, functionsCovered: 0, statements: 0, statementsCovered: 0};
for (const file of files) {
  const summary = map.fileCoverageFor(file).toSummary();
  rows.push({
    file: file.replaceAll('\\', '/'),
    lines: {total: summary.lines.total, covered: summary.lines.covered},
    branches: {total: summary.branches.total, covered: summary.branches.covered},
    functions: {total: summary.functions.total, covered: summary.functions.covered},
    statements: {total: summary.statements.total, covered: summary.statements.covered},
  });
  for (const key of Object.keys(totals)) {
    const kind = key.replace('Covered', '');
    totals[key] += summary[kind][key.endsWith('Covered') ? 'covered' : 'total'];
  }
}
const pct = (covered, total) => total ? `${(covered / total * 100).toFixed(2)} % (${covered}/${total})` : 'n/a';
const text = [
  'Renderer coverage (V8 → source maps)',
  `raw: ${rawPath}`,
  `converted: ${converted.length} bundle entries`,
  `statements: ${pct(totals.statementsCovered, totals.statements)}`,
  `lines: ${pct(totals.linesCovered, totals.lines)}`,
  `branches: ${pct(totals.branchesCovered, totals.branches)}`,
  `functions: ${pct(totals.functionsCovered, totals.functions)}`,
  '',
  ...rows.map((r) => `${r.file} | L ${r.lines.covered}/${r.lines.total} | B ${r.branches.covered}/${r.branches.total} | F ${r.functions.covered}/${r.functions.total}`),
  '',
  ...converted.filter((x) => x.error).map((x) => `ERROR ${x.url}: ${x.error}`),
].join('\n');
await writeFile(join(outDir, 'summary.txt'), text);
process.stdout.write(text + '\n');
