// Waechter fuer die Zweisprachigkeit der Oberflaeche.
//
// 1. Beide Woerterbuecher haben je Bereich dieselben Schluessel und Platzhalter.
// 2. Jeder im Quelltext woertlich benutzte Schluessel existiert.
// 3. Im Renderer steht kein Nutzertext mehr fest im Code (JSX-Text und die
//    ueblichen Text-Attribute), und im Main-Prozess kein deutscher Text
//    ausserhalb der Texttabelle.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readdirSync, readFileSync, statSync} from 'node:fs';
import {dirname, join, relative, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import ts from 'typescript';

const HERE = dirname(fileURLToPath(import.meta.url));
const DESKTOP = resolve(HERE, '..');
const RENDERER = join(DESKTOP, 'renderer');
const LOCALES = join(RENDERER, 'i18n', 'locales');
const LANGS = ['de', 'en'];

const readJson = (file) => JSON.parse(readFileSync(file, 'utf8'));
const namespaces = () => readdirSync(join(LOCALES, 'de')).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5)).sort();
const table = (lang, ns) => readJson(join(LOCALES, lang, `${ns}.json`));
const placeholders = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

function walk(dir, keep, out = []) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) {
      if (name !== 'node_modules' && name !== 'dist' && name !== 'locales') walk(full, keep, out);
    } else if (keep(name)) out.push(full);
  }
  return out;
}
const rel = (file) => relative(DESKTOP, file).replaceAll('\\', '/');

test('beide Sprachen haben dieselben Bereiche', () => {
  const en = readdirSync(join(LOCALES, 'en')).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5)).sort();
  assert.deepEqual(en, namespaces());
  const registry = readFileSync(join(RENDERER, 'i18n', 'locales.ts'), 'utf8');
  for (const ns of namespaces()) for (const lang of LANGS) {
    assert.ok(registry.includes(`./locales/${lang}/${ns}.json`), `locales.ts kennt ${lang}/${ns}.json nicht`);
  }
});

test('gleiche Schluessel, gleiche Platzhalter, keine leeren Texte', () => {
  const problems = [];
  let total = 0;
  for (const ns of namespaces()) {
    const de = table('de', ns);
    const en = table('en', ns);
    for (const key of Object.keys(de)) if (!(key in en)) problems.push(`${ns}.${key}: fehlt in en`);
    for (const key of Object.keys(en)) if (!(key in de)) problems.push(`${ns}.${key}: fehlt in de`);
    for (const [key, text] of Object.entries(de)) {
      total += 1;
      if (typeof text !== 'string' || !text.trim()) problems.push(`${ns}.${key}: leer (de)`);
      const other = en[key];
      if (other === undefined) continue;
      if (typeof other !== 'string' || !other.trim()) problems.push(`${ns}.${key}: leer (en)`);
      else if (placeholders(text).join() !== placeholders(other).join()) {
        problems.push(`${ns}.${key}: Platzhalter de {${placeholders(text)}} / en {${placeholders(other)}}`);
      }
    }
    for (const key of Object.keys(de)) {
      if (key.endsWith('_one') && !(`${key.slice(0, -4)}_other` in de)) problems.push(`${ns}.${key}: _other fehlt`);
      if (key.endsWith('_other') && !(`${key.slice(0, -6)}_one` in de)) problems.push(`${ns}.${key}: _one fehlt`);
    }
  }
  assert.deepEqual(problems, []);
  assert.ok(total > 300, `nur ${total} Texte: die Woerterbuecher sind nicht gefuellt`);
});

test('jeder woertlich benutzte Schluessel existiert', () => {
  const known = new Set();
  for (const ns of namespaces()) for (const key of Object.keys(table('de', ns))) known.add(`${ns}.${key}`);
  const has = (key) => known.has(key) || (known.has(`${key}_one`) && known.has(`${key}_other`));
  const missing = [];
  for (const file of walk(RENDERER, (n) => /\.tsx?$/.test(n))) {
    const text = readFileSync(file, 'utf8');
    for (const m of text.matchAll(/\b(?:t|hasKey)\(\s*'([a-z]+\.[^'$]+)'/g)) {
      if (!has(m[1])) missing.push(`${rel(file)}: ${m[1]}`);
    }
  }
  assert.deepEqual(missing, []);
});

// Attribute, deren Wert ein Mensch liest oder vorgelesen bekommt.
const TEXT_ATTRIBUTES = new Set(['aria-label', 'title', 'placeholder', 'alt', 'label', 'aria-description', 'aria-valuetext']);
// Woertliche Texte, die in jeder Sprache gleich sind.
const SAME_IN_EVERY_LANGUAGE = /^(Foley Sound Studio|English|Deutsch|WAV|FLAC|ZIP|PCM|Hz|kHz|dB|dBFS|ms|s|min|LUFS|OK|[A-Za-z]|v\d+|\d+(?:[.,]\d+)? ?(?:kHz|Hz|ms|s|dB|dBFS|bit))$/;
const hasWord = (text) => /\p{L}{2,}/u.test(text);

function hardCoded(file) {
  const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const hits = [];
  const note = (node, text) => {
    const clean = text.replace(/\s+/g, ' ').trim();
    if (!hasWord(clean) || SAME_IN_EVERY_LANGUAGE.test(clean)) return;
    const {line} = source.getLineAndCharacterOfPosition(node.getStart());
    hits.push(`${rel(file)}:${line + 1}: ${clean.slice(0, 60)}`);
  };
  const visit = (node) => {
    if (ts.isJsxText(node)) note(node, node.text);
    else if (ts.isJsxAttribute(node) && TEXT_ATTRIBUTES.has(node.name.getText()) && node.initializer) {
      const init = node.initializer;
      if (ts.isStringLiteral(init)) note(init, init.text);
      else if (ts.isJsxExpression(init) && init.expression
        && (ts.isStringLiteral(init.expression) || ts.isNoSubstitutionTemplateLiteral(init.expression))) {
        note(init, init.expression.text);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return hits;
}

test('im Renderer steht kein Nutzertext fest in JSX', () => {
  const hits = walk(RENDERER, (n) => n.endsWith('.tsx')).flatMap(hardCoded);
  assert.deepEqual(hits, []);
});

// Deutsche Texte in Zeichenketten: Umlaute oder zwei typische Woerter.
const GERMAN_WORDS = /\b(nicht|wird|wurde|wurden|werden|bitte|Datei|Dateien|Quelle|Quellen|Variante|Varianten|Fehler|fehlgeschlagen|Abbrechen|Ordner|keine|kein|ist|sind|oder|und|für|mit|zum|zur|eine|einen|noch|bereits|konnte|geladen|geöffnet|geschlossen|gespeichert|Auswahl|wählen)\b/g;
const looksGerman = (text) => /[äöüÄÖÜß]/.test(text) || (text.match(GERMAN_WORDS)?.length ?? 0) >= 2;

function germanLiterals(file, kind) {
  const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, kind);
  const hits = [];
  const visit = (node) => {
    let text = null;
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) text = node.text;
    else if (ts.isTemplateExpression(node)) text = [node.head.text, ...node.templateSpans.map((s) => s.literal.text)].join(' ');
    // Ein einzelnes kleingeschriebenes Wort ist ein Bezeichner (etwa ein
    // Spaltenname, den der Auftragsparser als Eingabe kennt), kein Text der Oberflaeche.
    if (text !== null && looksGerman(text) && !/^[\p{Ll}_-]+$/u.test(text)) {
      const {line} = source.getLineAndCharacterOfPosition(node.getStart());
      hits.push(`${rel(file)}:${line + 1}: ${text.replace(/\s+/g, ' ').slice(0, 60)}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return hits;
}

test('im Renderer steht kein deutscher Text in Zeichenketten', () => {
  const files = walk(RENDERER, (n) => /\.tsx?$/.test(n));
  const hits = files.flatMap((f) => germanLiterals(f, f.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS));
  assert.deepEqual(hits, []);
});

test('im Main-Prozess steht deutscher Text nur in der Texttabelle', () => {
  const files = [
    ...walk(join(DESKTOP, 'main'), (n) => n.endsWith('.mjs')),
    ...walk(join(DESKTOP, 'preload'), (n) => n.endsWith('.cjs')),
  ];
  // Die Texttabelle des Main-Prozesses enthaelt beide Sprachen und ist die
  // eine erlaubte Stelle.
  const tables = files.filter((f) => /\bde\s*:\s*[{(]/.test(readFileSync(f, 'utf8')) && /\ben\s*:\s*[{(]/.test(readFileSync(f, 'utf8')));
  assert.ok(tables.length >= 1, 'keine Texttabelle mit de und en im Main-Prozess gefunden');
  const hits = files.filter((f) => !tables.includes(f)).flatMap((f) => germanLiterals(f, ts.ScriptKind.JS));
  assert.deepEqual(hits, []);
});
