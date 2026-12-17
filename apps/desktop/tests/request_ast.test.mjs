// Request AST adapter tests. The reference mdast fixtures come from the
// Starter Kit; additional tests exercise real remark/GFM parsing, limits,
// warning paths and all documented error codes.
import test from 'node:test';
import assert from 'node:assert/strict';
import {unified} from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import {extractRequests} from '../main/lib/request_ast.mjs';

const t=value=>({type:'text',value});
const c=value=>({type:'tableCell',children:[t(value)]});
const row=(...values)=>({type:'tableRow',children:values.map(c)});
const table=(...rows)=>({type:'table',children:rows});
const root=(...children)=>({type:'root',children});
const h=value=>({type:'heading',children:[t(value)]});
const p=value=>({type:'paragraph',children:[t(value)]});
const parse=markdown=>unified().use(remarkParse).use(remarkGfm).parse(markdown);

test('table aliases, optional values and source list',()=>{
  const got=extractRequests(root(table(
    row('Kennung','Dateiname','Soll','Quellen','Loop'),
    row('PK1','door.wav','5','a.mp4; b.mp4','nein'))));
  assert.deepEqual(got.document.requests,[{id:'PK1',filename:'door.wav',
    expected_count:5,source_names:['a.mp4','b.mp4'],loop:false}]);
  assert.deepEqual(got.warnings,[]);
});

test('table header aliases are trimmed and case-insensitive',()=>{
  const got=extractRequests(root(table(
    row(' Request ID ',' Output filename ','Sollzahl','BESCHREIBUNG '),
    row('R-1','x.wav','null','desc'))));
  assert.deepEqual(got.document.requests,[{id:'R-1',filename:'x.wav',
    expected_count:null,target_description:'desc'}]);
});

test('scoped heading, bold inline code and list fields',()=>{
  const got=extractRequests(root(
    h('Request: PK1'),
    {type:'list',children:[{type:'listItem',children:[{type:'paragraph',children:[
      {type:'strong',children:[t('Filename:')]},t(' '),{type:'inlineCode',value:'hit.wav'}]}]}]},
    h('Example'),p('Filename: fake.wav')));
  assert.deepEqual(got.document.requests,[{id:'PK1',filename:'hit.wav'}]);
});

test('real remark heading, list and ignored prose',()=>{
  const markdown=[
    '# Request: PK-SFX-003','',
    '- **Filename:** `wind_ambience.wav`','- **Soll:** 3','- **Loop:** ja',
    '- **Beschreibung:** steady wind','',
    '## Nicht importiertes Beispiel','',
    '```json','{"schema_version":1,"requests":[{"id":"EXAMPLE"}]}','```','',
  ].join('\n');
  const got=extractRequests(parse(markdown));
  assert.deepEqual(got.document.requests,[{id:'PK-SFX-003',filename:'wind_ambience.wav',
    expected_count:3,loop:true,target_description:'steady wind'}]);
  assert.deepEqual(got.warnings,['IGNORED_NON_REQUEST_BLOCK']);
});

test('real remark table and request scope',()=>{
  const markdown='| Kennung | Dateiname | Soll | Quellen | Loop |\n|---|---|---:|---|---|\n'
    +'| PK-001 | wooden_door_close.wav | 5 | take01.mp4; take02.mp4 | nein |\n';
  const got=extractRequests(parse(markdown));
  assert.deepEqual(got.document.requests,[{id:'PK-001',filename:'wooden_door_close.wav',
    expected_count:5,source_names:['take01.mp4','take02.mp4'],loop:false}]);
});

test('ambiguous fields rejected but identical values deduplicate',()=>{
  assert.throws(()=>extractRequests(root(h('Request: R'),p('Filename: a.wav'),
    p('Dateiname: b.wav'))),/AMBIGUOUS_FIELD/);
  const got=extractRequests(root(h('Request: R'),p('Filename: a.wav'),
    p('Dateiname: a.wav')));
  assert.deepEqual(got.document.requests,[{id:'R',filename:'a.wav'}]);
});

test('optional, empty, null, boolean and invalid values',()=>{
  const got=extractRequests(root(h('Request: R'),p('Filename:'),p('Soll: null'),
    p('Loop: NEIN'),p('Quellen: a.mp4; b.mp4; c.mp4')));
  assert.deepEqual(got.document.requests,[{id:'R',expected_count:null,loop:false,
    source_names:['a.mp4','b.mp4','c.mp4']}]);
  assert.throws(()=>extractRequests(root(h('Request: R'),p('Soll: 1x'))),
    /BAD_EXPECTED_COUNT/);
  assert.throws(()=>extractRequests(root(h('Request: R'),p('Loop: maybe'))),
    /BAD_LOOP/);
});

test('two heading requests and field lists',()=>{
  const got=extractRequests(root(
    h('Anforderung: A.1'),p('Name: first'),
    h('Request: B-2'),p('Scope: request'),p('Scope: request')));
  assert.deepEqual(got.document.requests,[{id:'A.1',label:'first'},
    {id:'B-2',scope:'request'}]);
});

test('invalid heading IDs and unsupported headings',()=>{
  assert.throws(()=>extractRequests(root(h('Request: '),p('Name: x'))),
    /NO_SUPPORTED_REQUESTS/);
  assert.throws(()=>extractRequests(root(h('Request: a b'),p('Name: x'))),
    /NO_SUPPORTED_REQUESTS/);
  const longId='R'+'x'.repeat(128);
  const got=extractRequests(root(
    {type:'heading',children:[t('Request: '),{type:'link',url:'https://example.invalid',
      children:[t(longId)]}]},
    h('Request: R2')));
  assert.deepEqual(got.document.requests,[{id:'R2'}]);
  assert.deepEqual(got.warnings,['UNSUPPORTED_HEADING']);
});

test('unknown table headers cannot silently disappear',()=>{
  assert.throws(()=>extractRequests(root(table(
    row('ID','weird'),row('R','x')))),/AMBIGUOUS_OR_UNKNOWN_HEADER/);
  assert.throws(()=>extractRequests(root(table(
    row('ID','Name','name'),row('R','a','b')))),/AMBIGUOUS_OR_UNKNOWN_HEADER/);
});

test('table without ID and ragged table rows',()=>{
  assert.throws(()=>extractRequests(root(table(row('Name'),row('foo')))),
    /NO_SUPPORTED_REQUESTS/);
  assert.throws(()=>extractRequests(root(table(row('ID','Name'),row('R')))),
    /TABLE_WIDTH/);
  assert.throws(()=>extractRequests(root(table(row('ID'),row('R','extra')))),
    /TABLE_WIDTH/);
});

test('table header with unsupported inline is skipped with warning',()=>{
  const got=extractRequests(root(
    table({type:'tableRow',children:[{type:'tableCell',children:[
      {type:'link',url:'https://example.invalid',children:[t('ID')]}]}]}),
    h('Request: R')));
  assert.deepEqual(got.document.requests,[{id:'R'}]);
  assert.deepEqual(got.warnings,['UNSUPPORTED_TABLE']);
});

test('links are not resolved as filename text',()=>{
  assert.throws(()=>extractRequests(root(h('Request: R'),{type:'paragraph',
    children:[t('Filename: '),{type:'link',url:'https://example.com',children:[t('x.wav')]}]})),
  /UNSUPPORTED_INLINE/);
  assert.throws(()=>extractRequests(root(h('Request: R'),{type:'paragraph',
    children:[{type:'html',value:'<b>x</b>'}]})),/UNSUPPORTED_INLINE/);
});

test('field context supports break, emphasis and inline code',()=>{
  const got=extractRequests(root(h('Request: R'),{type:'paragraph',children:[
    t('Filename: '),{type:'emphasis',children:[t('a')]},{type:'break'},
    {type:'inlineCode',value:'b'},t('.wav')]}));
  assert.deepEqual(got.document.requests,[{id:'R',filename:'a\nb.wav'}]);
});

test('unknown section content and field lists',()=>{
  const got=extractRequests(root(h('Request: R'),p('just prose'),p('Name: x')));
  assert.deepEqual(got.document.requests,[{id:'R',label:'x'}]);
  assert.deepEqual(got.warnings,['UNSUPPORTED_SECTION_CONTENT']);
  assert.throws(()=>extractRequests(root(h('Request: R'),{type:'list',children:[
    {type:'listItem',children:[]}]})),/UNSUPPORTED_FIELD_LIST/);
  assert.throws(()=>extractRequests(root(h('Request: R'),{type:'list',children:[
    {type:'listItem',children:[p('Name: x'),p('Name: y')]}]})),/UNSUPPORTED_FIELD_LIST/);
});

test('example fences and HTML ignored, explicit raw JSON block preserved',()=>{
  const ast=root({type:'code',lang:'json',value:'{"a":1,"a":2}'},
    {type:'html',value:'<script>bad()</script>'},h('Request: R'),p('Filename: hit.wav'));
  assert.equal(extractRequests(ast).document.requests.length,1);
  assert.equal(extractRequests(ast,{jsonBlockIndex:0}).raw,'{"a":1,"a":2}');
});

test('real remark fenced JSON is preserved only with explicit index',()=>{
  const markdown='```json\n{"a":1,"a":2}\n```\n';
  const ast=parse(markdown);
  assert.throws(()=>extractRequests(ast),/NO_SUPPORTED_REQUESTS/);
  assert.deepEqual(extractRequests(ast,{jsonBlockIndex:0}),
    {kind:'json',raw:'{"a":1,"a":2}'});
});

test('json block option validates index and node shape',()=>{
  const ast=root(p('Name: x'));
  for(const index of ['0',1.5,-1,NaN,Infinity])assert.throws(
    ()=>extractRequests(ast,{jsonBlockIndex:index}),/BAD_BLOCK_INDEX/);
  assert.throws(()=>extractRequests(ast,{jsonBlockIndex:0}),/NOT_JSON_BLOCK/);
  assert.throws(()=>extractRequests(ast,{jsonBlockIndex:99}),/NOT_JSON_BLOCK/);
  const notString=root({type:'code',lang:'json',value:5});
  assert.throws(()=>extractRequests(notString,{jsonBlockIndex:0}),/NOT_JSON_BLOCK/);
});

test('no inferred requests from prose',()=>{
  assert.throws(()=>extractRequests(root(p('Filename: foo.wav'))),
    /NO_SUPPORTED_REQUESTS/);
});

test('invalid root and child nodes',()=>{
  for(const tree of [null,{}, {type:'root',children:'no'}, {type:'root',children:[null]}])
    assert.throws(()=>extractRequests(tree),/BAD_AST|AST_LIMIT/);
});

test('AST depth and node-count limits',()=>{
  let node={type:'paragraph',children:[t('x')]};
  for(let i=0;i<66;i++)node={type:'blockquote',children:[node]};
  assert.throws(()=>extractRequests(root(node)),/AST_LIMIT/);
  const huge=root(...Array.from({length:50000},()=>({type:'text',value:'x'})));
  assert.throws(()=>extractRequests(huge),/AST_LIMIT/);
});

test('request count limit',()=>{
  const rows=[row('ID')];
  for(let i=0;i<2001;i++)rows.push(row('R'+i));
  assert.throws(()=>extractRequests(root(table(...rows))),/REQUEST_LIMIT/);
});

test('all alias families convert and warnings are deduplicated',()=>{
  const got=extractRequests(root(
    h('Request: R'),
    p('Request-ID: R'),p('Wunsch-Dateiname: f.wav'),p('Asset Name: f.wav'),
    p('Expected_count: 2'),p('Quellen: one; two'),p('Target_description: d'),
    p('Unknown: ignored'),p('Still unknown')));
  assert.deepEqual(got.document.requests,[{id:'R',filename:'f.wav',
    expected_count:2,source_names:['one','two'],target_description:'d'}]);
  assert.deepEqual(got.warnings,['UNSUPPORTED_SECTION_CONTENT']);
});
