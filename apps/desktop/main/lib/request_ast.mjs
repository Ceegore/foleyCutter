// Consume a trusted mdast from remark-parse + remark-gfm, never renderer HTML.
// This is an AST adapter, NOT a second Markdown parser. Problems are reported
// per row in `issues` ({severity,code,line,detail}); one bad row or an unknown
// column never rejects the document. `lines` runs parallel to the requests.
import {mainText} from './main_text.mjs';
const aliases = new Map(Object.entries({id:'id','request id':'id','request-id':'id','kennung':'id',
  'auftrags-id':'id',auftrag:'id',
  filename:'filename',dateiname:'filename','wunsch-dateiname':'filename','output filename':'filename','asset name':'filename',
  datei:'filename',label:'label',name:'label',bezeichnung:'label',titel:'label',
  expected_count:'expected_count',soll:'expected_count',sollzahl:'expected_count',anzahl:'expected_count',
  'stück':'expected_count',stueck:'expected_count','stückzahl':'expected_count',menge:'expected_count',
  count:'expected_count',qty:'expected_count',
  scope:'scope',geltungsbereich:'scope',loop:'loop',prompt:'prompt',
  target_description:'target_description',beschreibung:'target_description',description:'target_description',
  source_names:'source_names',quellen:'source_names',quelle:'source_names',quelldateien:'source_names'}));
const scopes=new Map(Object.entries({request:'request',auftrag:'request',source:'source',quelle:'source','pro quelle':'source'}));
const ID=/^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/;

const lineOf=node=>Number.isInteger(node?.position?.start?.line)?node.position.start.line:null;
// Text of a node. Links and images contribute their text, inline HTML nothing.
function inline(node,onHtml,depth=0){
  if(depth>32||!node||typeof node!=='object')throw new Error('AST_LIMIT');
  if(node.type==='html'){
    if(/^<br\s*\/?>$/i.test(node.value??''))return ' ';
    onHtml?.(node);return '';
  }
  if(node.type==='break')return '\n';
  if(node.type==='image'||node.type==='imageReference')return node.alt??'';
  if(typeof node.value==='string')return node.value;
  return (node.children||[]).map(n=>inline(n,onHtml,depth+1)).join('');
}
function key(v){return aliases.get(v.trim().toLowerCase());}
function convert(k,v){
  v=v.trim(); if(!v)return undefined;
  if(k==='expected_count'){
    if(['null','unbekannt','offen','-','?'].includes(v.toLowerCase()))return null;
    const m=/^(?:[x×]\s*)?(\d{1,6})\s*(?:[x×]|stück|stueck|stk\.?|mal)?$/i.exec(v);
    if(!m)throw new Error('BAD_EXPECTED_COUNT'); return Number(m[1]);
  }
  if(k==='loop'){
    if(['true','ja','yes'].includes(v.toLowerCase()))return true;
    if(['false','nein','no'].includes(v.toLowerCase()))return false;
    throw new Error('BAD_LOOP');
  }
  if(k==='scope')return scopes.get(v.toLowerCase())??v;
  if(k==='source_names')return v.split(';').map(x=>x.trim()).filter(Boolean);
  return v;
}
export function extractRequests(tree,{jsonBlockIndex=null}={}){
  if(tree?.type!=='root'||!Array.isArray(tree.children))throw new Error('BAD_AST');
  // AST generated in Main from bounded input, also bound the node count.
  const stack=[[tree,0]];let count=0;
  while(stack.length){const [n,d]=stack.pop();if(++count>50000||d>64)throw new Error('AST_LIMIT');
    if(!n||typeof n!=='object')throw new Error('BAD_AST');
    for(const c of n.children||[])stack.push([c,d+1]);}
  if(jsonBlockIndex!==null){
    if(!Number.isInteger(jsonBlockIndex)||jsonBlockIndex<0)throw new Error('BAD_BLOCK_INDEX');
    const n=tree.children[jsonBlockIndex];
    if(n?.type!=='code'||n.lang!=='json'||typeof n.value!=='string')throw new Error('NOT_JSON_BLOCK');
    // Raw JSON goes to Python strict_json; JS JSON.parse would lose duplicate keys.
    return {kind:'json',raw:n.value};
  }
  let section=null;const found=[],issues=[];
  const warn=(code,line,detail=null)=>issues.push({severity:'warning',code,line,detail:detail?.trim().slice(0,80)||null});
  const textOf=node=>inline(node,html=>warn('HTML_IGNORED',lineOf(html)??lineOf(node),html.value));
  const open=line=>({row:{},line,error:null,heading:null});
  function put(entry,k,v,line){
    try{
      const next=convert(k,v);
      if(next===undefined)return;
      if(Object.hasOwn(entry.row,k)&&JSON.stringify(entry.row[k])!==JSON.stringify(next))throw new Error('AMBIGUOUS_FIELD');
      entry.row[k]=next;
    }catch(e){entry.error??={severity:'error',code:e.message,line,detail:v.trim().slice(0,80)};}
  }
  function close(entry){
    if(entry.heading&&!entry.row.label&&!entry.row.filename)entry.row.label=entry.heading;
    if(entry.error)issues.push(entry.error);
    // An empty table row is no request at all.
    else if(Object.keys(entry.row).length)found.push(entry);
  }
  function flush(){if(section){close(section);section=null;}}
  // A paragraph may hold several fields on consecutive lines.
  function fields(n){
    const start=lineOf(n);
    textOf(n).split('\n').forEach((text,i)=>{
      if(!text.trim())return;
      const line=start===null?null:start+i;
      const m=/^([^:]+):\s*(.*)$/.exec(text);
      if(!m||!key(m[1]))warn('UNSUPPORTED_SECTION_CONTENT',line,text);
      else put(section,key(m[1]),m[2],line);
    });
  }
  function table(n){
    const [head,...rows]=n.children||[];
    if(!head)return;
    const names=(head.children||[]).map(c=>textOf(c).trim());
    const keys=names.map(key);
    if(!keys.some(k=>k==='id'||k==='label'||k==='filename')){warn('TABLE_WITHOUT_REQUEST_ID',lineOf(n));return;}
    keys.forEach((k,i)=>{if(!k)warn('UNKNOWN_COLUMN',lineOf(head),names[i]||mainText('column',{n:i+1}));});
    for(const row of rows){
      const entry=open(lineOf(row));
      (row.children||[]).forEach((c,i)=>{if(keys[i])put(entry,keys[i],textOf(c).replace(/\n/g,' '),entry.line);});
      close(entry);
    }
  }
  for(const n of tree.children){
    if(n.type==='heading'){
      flush();
      const m=/^(?:Request|Anforderung|Auftrag)\s*:\s*(.*)$/i.exec(textOf(n).trim());
      if(!m)continue;
      section=open(lineOf(n));
      const split=/^(\S+)\s+[-–—]\s+(.+)$/.exec(m[1]);
      if(ID.test(m[1]))section.row.id=m[1];
      else if(split&&ID.test(split[1])){section.row.id=split[1];section.heading=split[2];}
      else section.heading=m[1]||null;
    }else if(n.type==='table'){
      flush();table(n);
    }else if(n.type==='code'||n.type==='html'||n.type==='blockquote'){
      warn('IGNORED_NON_REQUEST_BLOCK',lineOf(n));
    }else if(section&&n.type==='paragraph')fields(n);
    else if(section&&n.type==='list'){
      for(const item of n.children||[]){
        if(!item.children?.length)warn('UNSUPPORTED_SECTION_CONTENT',lineOf(item));
        for(const part of item.children||[]){
          if(part.type==='paragraph')fields(part);
          else warn(part.type==='list'?'SUB_LIST_IGNORED':'UNSUPPORTED_SECTION_CONTENT',lineOf(part),
            part.type==='list'?textOf(part.children?.[0]??part):null);
        }
      }
    }else if(section)warn('UNSUPPORTED_SECTION_CONTENT',lineOf(n));
  }
  flush();
  if(!found.length){
    const failed=issues.find(i=>i.severity==='error');
    if(failed)throw new Error(failed.code);
    return fallback(tree);
  }
  if(found.length>2000)throw new Error('REQUEST_LIMIT');
  return {kind:'requests',document:{schema_version:1,requests:found.map(e=>e.row)},
    warnings:[...new Set(issues.filter(i=>i.severity==='warning').map(i=>i.code))],
    issues,lines:found.every(e=>e.line!==null)?found.map(e=>e.line):null};
}
// No headed section and no table: a single fenced JSON catalogue, or a plain
// top-level list with one request per item. Both are parsed in Python, which
// owns those rules. Prose is never turned into requests.
function fallback(tree){
  const blocks=tree.children.filter(n=>n.type==='code'&&typeof n.value==='string'
    &&/^\s*[{[]/.test(n.value)&&n.value.includes('"requests"'));
  // Leading newlines keep the document's line numbers in error messages.
  if(blocks.length===1)return {kind:'json',raw:'\n'.repeat(lineOf(blocks[0])??0)+blocks[0].value};
  const lines=[];
  for(const list of tree.children)if(list.type==='list')for(const item of list.children||[]){
    const text=item.children?.[0]?.type==='paragraph'?inline(item.children[0]).trim():'';
    if(!text)continue;
    const line=lineOf(item);
    while(line!==null&&lines.length<line-1)lines.push('');
    lines.push('- '+text.replace(/\s*\n\s*/g,' '));
  }
  if(!lines.length)throw new Error('NO_SUPPORTED_REQUESTS');
  return {kind:'txt',raw:lines.join('\n')};
}
