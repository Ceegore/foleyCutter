// Chunked/paged import bridge: files are sent in slices of 16, folders are
// enumerated by the engine through file_limit/file_offset pages.
import {createHash} from 'node:crypto';

const SLICE=16;
const MAX_PATHS=500;
const CALL_TIMEOUT_MS=15*60*1000;

function fail(code){const e=new Error(code);e.code=code;return e;}

function mutationToken(method,base,index){
  return createHash('sha256').update(`${method}\u0000${base}\u0000${index}`).digest('hex');
}

export async function importWindows({method,params,folder,client,validateParams,validateResult,guard}){
  if(typeof guard!=='function')throw fail('BRIDGE_NO_GUARD');
  if(!Array.isArray(params?.paths))throw fail('BAD_PARAMS');
  let total=folder?1:params.paths.length;
  if(!folder&&total>MAX_PATHS)throw fail('TOO_MANY_PATHS');
  validateParams(method,{...params,paths:params.paths.slice(0,SLICE)});

  const aggregated={items:[],errors:[]};
  let listingId=null;

  for(let offset=0;offset<total;offset+=SLICE){
    const q={...params,paths:folder?params.paths:params.paths.slice(offset,offset+SLICE)};
    if(method==='import.commit')q.mutation_token=mutationToken(method,params.mutation_token,offset);
    if(folder){
      q.file_limit=SLICE;
      q.file_offset=offset;
      if(offset>0)q.listing_id=listingId;
    }

    validateParams(method,q);
    guard();

    let result;
    try{
      result=await client.call(method,q,CALL_TIMEOUT_MS);
    }catch(e){
      if(offset===0){
        if(e&&e.code==='TIMEOUT')throw fail('STATUS_UNKNOWN');
        if(e&&typeof e.code==='string'){const err=new Error(String(e.message||e.code));err.code=e.code;throw err;}
        throw fail('CONTROLLER_UNAVAILABLE');
      }
      const err=fail('IMPORT_PARTIAL');
      err.cause=e&&typeof e.code==='string'?e.code:undefined;
      throw err;
    }

    guard();

    const bad=offset===0?'BAD_RESULT':'IMPORT_PARTIAL';
    if(!result||!Array.isArray(result.items)||!Array.isArray(result.errors))throw fail(bad);
    validateResult(method,result);

    if(folder){
      if(!Number.isInteger(result.file_total)||result.file_total<0||result.file_total>MAX_PATHS)throw fail(bad);
      if(typeof result.listing_id!=='string'||!/^[0-9a-f]{64}$/.test(result.listing_id))throw fail(bad);
      if(offset===0){
        listingId=result.listing_id;
        total=result.file_total;
      }else if(result.listing_id!==listingId||result.file_total!==total){
        throw fail('IMPORT_PARTIAL');
      }
    }
    aggregated.items.push(...result.items);
    aggregated.errors.push(...result.errors);
  }

  return aggregated;
}
