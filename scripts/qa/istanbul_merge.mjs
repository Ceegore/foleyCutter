// Merge static Istanbul coverage objects written by the instrumented renderer.
// Usage: node scripts/qa/istanbul_merge.mjs <outDir> <coverage1.json> [coverage2.json ...]
import {createRequire} from 'node:module';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {join, resolve, relative} from 'node:path';
import {fileURLToPath} from 'node:url';

const repo = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const require = createRequire(join(repo, '.local', 'qa', 'node-lib', 'noop.js'));
const {createCoverageMap} = require('istanbul-lib-coverage');

const [outDirArg, ...inputArgs] = process.argv.slice(2);
if (!outDirArg || inputArgs.length === 0) {
  process.stderr.write('usage: node istanbul_merge.mjs <outDir> <coverage1.json> [coverage2.json ...]\n');
  process.exit(2);
}
const outDir = resolve(outDirArg);
const map = createCoverageMap({});
for (const input of inputArgs) {
  const data = JSON.parse(await readFile(resolve(input), 'utf8'));
  map.merge(data);
}
await mkdir(outDir, {recursive: true});
await writeFile(join(outDir, 'coverage-final.json'), JSON.stringify(map.toJSON(), null, 2));

const files = map.files().sort();
const totals = {
  statements: {total: 0, covered: 0},
  branches: {total: 0, covered: 0},
  functions: {total: 0, covered: 0},
  lines: {total: 0, covered: 0},
};
const lines = ['Static Istanbul renderer coverage (Babel instrumentation)', ''];
lines.push(`inputs: ${inputArgs.length}`);
for (const file of files) {
  const summary = map.fileCoverageFor(file).toSummary();
  for (const kind of Object.keys(totals)) {
    totals[kind].total += summary[kind].total;
    totals[kind].covered += summary[kind].covered;
  }
}
const pct = (kind) => totals[kind].total
  ? `${(totals[kind].covered / totals[kind].total * 100).toFixed(2)} % (${totals[kind].covered}/${totals[kind].total})`
  : 'n/a';
lines.push(`statements: ${pct('statements')}`);
lines.push(`lines: ${pct('lines')}`);
lines.push(`branches: ${pct('branches')}`);
lines.push(`functions: ${pct('functions')}`);
lines.push('');
for (const file of files) {
  const summary = map.fileCoverageFor(file).toSummary();
  const name = relative(repo, file).replaceAll('\\', '/');
  lines.push(`${name} | L ${summary.lines.covered}/${summary.lines.total} | B ${summary.branches.covered}/${summary.branches.total} | F ${summary.functions.covered}/${summary.functions.total}`);
}
await writeFile(join(outDir, 'summary.txt'), lines.join('\n') + '\n', 'utf8');
process.stdout.write(lines.slice(0, 9).join('\n') + '\n');
