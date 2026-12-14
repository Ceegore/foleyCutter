// Consume a trusted mdast from remark-parse + remark-gfm, never renderer HTML.
// This is an AST adapter, NOT a second Markdown parser.
const aliases = new Map(Object.entries({id:'id','request id':'id','request-id':'id','kennung':'id',
  filename:'filename',dateiname:'filename','wunsch-dateiname':'filename','output filename':'filename','asset name':'filename',
  label:'label',name:'label',expected_count:'expected_count',soll:'expected_count',sollzahl:'expected_count',
  scope:'scope',loop:'loop',prompt:'prompt',target_description:'target_description',beschreibung:'target_description',
  source_names:'source_names',quellen:'source_names',quelldateien:'source_names'}));
function inline(node,depth=0){
  if(depth>32||!node||typeof node!=='object')throw new Error('AST_LIMIT');
  if(['text','inlineCode'].includes(node.type)&&typeof node.value==='string')return node.value;
  if(node.type==='break')return '\n';
  if(['paragraph','heading','tableCell','strong','emphasis'].includes(node.type)&&Array.isArray(node.children))
    return node.children.map(n=>inline(n,depth+1)).join('');
  throw new Error('UNSUPPORTED_INLINE');
}
function key(v){return aliases.get(v.trim().toLowerCase());}
function convert(k,v){
  v=v.trim(); if(!v)return undefined;
  if(k==='expected_count'){
    if(v==='null')return null;
    if(!/^\d{1,6}$/.test(v))throw new Error('BAD_EXPECTED_COUNT'); return Number(v);
  }
  if(k==='loop'){
    if(['true','ja'].includes(v.toLowerCase()))return true;
    if(['false','nein'].includes(v.toLowerCase()))return false;
    throw new Error('BAD_LOOP');
  }
  if(k==='source_names')return v.split(';').map(x=>x.trim());
  return v;
}
function put(row,k,v){
  if(!k)throw new Error('UNKNOWN_FIELD'); const next=convert(k,v);
  if(next===undefined)return;
  if(Object.hasOwn(row,k)&&JSON.stringify(row[k])!==JSON.stringify(next))throw new Error('AMBIGUOUS_FIELD');
  row[k]=next;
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
  let section=null;const requests=[],warnings=[];
  function flush(){if(section){requests.push(section);section=null;}}
  function field(n){const v=inline(n);const m=/^([^:\n]+):\s*([\s\S]*)$/.exec(v);
    if(!m||!key(m[1])){warnings.push('UNSUPPORTED_SECTION_CONTENT');return;}
    put(section,key(m[1]),m[2]);}
  for(const n of tree.children){
    if(n.type==='heading'){
      flush();let heading;try{heading=inline(n).trim();}catch{warnings.push('UNSUPPORTED_HEADING');continue;}
      const m=/^(?:Request|Anforderung)\s*:\s*([A-Za-z0-9][A-Za-z0-9_.-]{0,127})$/i.exec(heading);
      if(m)section={id:m[1]};
    }else if(n.type==='table'){
      flush();const [head,...rows]=n.children||[];
      if(!head)continue;let keys;try{keys=head.children.map(c=>key(inline(c)));}catch{warnings.push('UNSUPPORTED_TABLE');continue;}
      if(!keys.includes('id')){warnings.push('TABLE_WITHOUT_REQUEST_ID');continue;}
      if(keys.some(k=>!k)||new Set(keys).size!==keys.length)throw new Error('AMBIGUOUS_OR_UNKNOWN_HEADER');
      for(const row of rows){if(row.children.length!==keys.length)throw new Error('TABLE_WIDTH');const r={};row.children.forEach((c,i)=>put(r,keys[i],inline(c)));requests.push(r);}
    }else if(n.type==='code'||n.type==='html'||n.type==='blockquote'){
      warnings.push('IGNORED_NON_REQUEST_BLOCK');
    }else if(section&&n.type==='paragraph')field(n);
    else if(section&&n.type==='list'){
      for(const item of n.children){if(item.children?.length!==1||item.children[0].type!=='paragraph')throw new Error('UNSUPPORTED_FIELD_LIST');field(item.children[0]);}
    }else if(section)warnings.push('UNSUPPORTED_SECTION_CONTENT');
  }
  flush();if(!requests.length)throw new Error('NO_SUPPORTED_REQUESTS');
  if(requests.length>2000)throw new Error('REQUEST_LIMIT');
  return {kind:'requests',document:{schema_version:1,requests},warnings:[...new Set(warnings)]};
}
