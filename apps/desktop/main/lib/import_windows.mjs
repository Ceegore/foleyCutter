// Import in Haeppchen: Main loest Ordner in eine feste Dateiliste auf und
// schickt sie in kleinen Paketen an die Engine. Dadurch meinen Vorschau und
// Import dieselben Dateien, jede Datei kann ihre eigene Tonspur haben, und
// eine Handvoll langer Videos sprengt nie das Zeitlimit eines Aufrufs.
import {createHash} from 'node:crypto';
import {lstat,readdir} from 'node:fs/promises';
import {basename,extname,join} from 'node:path';

// Spiegel von engine/foley_engine/lib/media.py FORMATS (Test vergleicht beide).
export const SUPPORTED_EXTENSIONS=Object.freeze([
  'mp4','m4v','mov','mkv','webm','avi','mts','m2ts',
  'wav','flac','mp3','ogg','opus','m4a','aac','aif','aiff',
]);
export const MAX_FILES=500;
const SLICE=16;
// Stark komprimiert sind 32 MiB schon eine bis zwei Stunden Ton. So traegt ein
// Paket hoechstens etwa eine lange Datei und bleibt weit unter dem Zeitlimit.
const SLICE_BYTES=32*1024*1024;
const MAX_DEPTH=16;
const CALL_TIMEOUT_MS=15*60*1000;
const SUPPORTED=new Set(SUPPORTED_EXTENSIONS.map(e=>`.${e}`));

function fail(code){const e=new Error(code);e.code=code;return e;}
const fold=(s)=>s.toLowerCase();

function mutationToken(method,base,index){
  return createHash('sha256').update(`${method}\u0000${base}\u0000${index}`).digest('hex');
}

/** Dateien und Ordner -> sortierte Dateiliste ohne Duplikate. */
export async function expandPaths(paths){
  const found=[],errors=[];
  const problem=(name,code)=>{if(errors.length<MAX_FILES)errors.push({basename:name,code});};
  async function add(path,rel){
    try{found.push({path,key:fold(rel),size:(await lstat(path)).size});}
    catch{problem(basename(path),'SOURCE_MISSING');return;}
    if(found.length>MAX_FILES)throw fail('TOO_MANY_FILES');
  }
  async function walk(dir,rel,depth){
    if(depth>MAX_DEPTH){problem(basename(dir),'RECURSE_DEPTH');return;}
    let entries;
    try{entries=await readdir(dir,{withFileTypes:true});}
    catch{problem(basename(dir),'SOURCE_MISSING');return;}
    for(const e of entries){
      const path=join(dir,e.name);
      // Verknuepfungen und Junctions sind weder isFile noch isDirectory.
      if(e.isDirectory())await walk(path,`${rel}/${e.name}`,depth+1);
      else if(e.isFile()){
        if(SUPPORTED.has(fold(extname(e.name))))await add(path,`${rel}/${e.name}`);
        else problem(e.name,'UNSUPPORTED_SOURCE_FORMAT');
      }
    }
  }
  for(const path of paths){
    let st;
    try{st=await lstat(path);}catch{problem(basename(path),'SOURCE_MISSING');continue;}
    if(st.isDirectory())await walk(path,basename(path),0);
    else await add(path,basename(path));
  }
  found.sort((a,b)=>a.key<b.key?-1:a.key>b.key?1:0);
  const seen=new Set(),files=[];
  for(const f of found){
    const id=fold(f.path);
    if(seen.has(id))continue;
    seen.add(id);files.push(f);
  }
  return {paths:files.map(f=>f.path),sizes:files.map(f=>f.size),errors};
}

// Ein Paket hat genau eine Tonspurwahl. In der Vorschau ist jeder Dateiname im
// Paket eindeutig, damit sich ein Ergebnis seiner Datei zuordnen laesst.
function slices(paths,sizes,streams,uniqueNames){
  const out=[];
  let cur=null;
  paths.forEach((path,index)=>{
    const stream=streams[index]??null;
    const name=fold(basename(path));
    const size=sizes[index]??0;
    if(!cur||cur.paths.length>=SLICE||cur.stream!==stream
      ||(uniqueNames?cur.names.has(name):cur.bytes+size>SLICE_BYTES)){
      cur={start:index,stream,paths:[],names:new Set(),bytes:0};out.push(cur);
    }
    cur.paths.push(path);cur.names.add(name);cur.bytes+=size;
  });
  return out;
}

/**
 * `streams` bildet Listenindex -> Tonspurindex ab. Vorschau-Eintraege bekommen
 * den Listenindex als `ref`, damit die Oberflaeche ihn zurueckgeben kann.
 */
export async function importWindows({method,params,sizes=[],streams={},client,validateParams,validateResult,guard,onProgress}){
  if(typeof guard!=='function')throw fail('BRIDGE_NO_GUARD');
  const paths=params?.paths;
  if(!Array.isArray(paths))throw fail('BAD_PARAMS');
  if(paths.length>MAX_FILES)throw fail('TOO_MANY_FILES');
  const preview=method==='import.preview';
  const aggregated={items:[],errors:[]};
  let done=0;
  onProgress?.({done,total:paths.length});
  for(const slice of slices(paths,sizes,streams,preview)){
    const q={...params,paths:slice.paths};
    if(slice.stream!==null)q.stream_index=slice.stream;
    if(!preview)q.mutation_token=mutationToken(method,params.mutation_token,slice.start);
    validateParams(method,q);
    guard();

    const first=slice.start===0;
    let result;
    try{
      result=await client.call(method,q,CALL_TIMEOUT_MS);
    }catch(e){
      if(first){
        if(e&&e.code==='TIMEOUT')throw fail('STATUS_UNKNOWN');
        if(e&&typeof e.code==='string')throw e;
        throw fail('CONTROLLER_UNAVAILABLE');
      }
      const err=fail('IMPORT_PARTIAL');
      err.cause=e&&typeof e.code==='string'?e.code:undefined;
      throw err;
    }
    guard();
    if(!result||!Array.isArray(result.items)||!Array.isArray(result.errors))throw fail(first?'BAD_RESULT':'IMPORT_PARTIAL');
    validateResult(method,result);

    if(preview){
      const refs=new Map(slice.paths.map((p,i)=>[fold(basename(p)),slice.start+i]));
      for(const item of result.items){
        const ref=refs.get(fold(String(item?.basename)));
        aggregated.items.push(ref===undefined?item:{...item,ref});
      }
    }else aggregated.items.push(...result.items);
    aggregated.errors.push(...result.errors);
    done+=slice.paths.length;
    onProgress?.({done,total:paths.length});
  }
  return aggregated;
}
