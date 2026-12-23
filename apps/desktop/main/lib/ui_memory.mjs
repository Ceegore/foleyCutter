// Merkt sich zuletzt benutzte Projekte und Ordner. Nur Main kennt die Pfade;
// der Renderer bekommt Kennungen und Tokens. Ohne lesbare Datei beginnt die
// Anwendung einfach ohne Erinnerung.
import {readFileSync,mkdirSync,renameSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {isLang} from './main_text.mjs';
import {dirname,isAbsolute} from 'node:path';

const MAX_PROJECTS=5;
const MAX_TARGETS=50;
const KINDS=new Set(['folder','zip','managed']);
const plain=(v)=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const path=(v)=>typeof v==='string'&&isAbsolute(v)&&!v.includes('\x00')?v:null;
export const projectKey=(p)=>createHash('sha256').update(p.toLowerCase()).digest('hex');

export function createUiMemory(file){
  let data={projects:[],dirs:{},targets:[],lang:null};
  try{
    const raw=JSON.parse(readFileSync(file,'utf8'));
    if(plain(raw)){
      if(isLang(raw.lang))data.lang=raw.lang;
      if(Array.isArray(raw.projects))data.projects=raw.projects.filter(p=>plain(p)&&path(p.path)&&typeof p.name==='string').slice(0,MAX_PROJECTS);
      if(plain(raw.dirs))data.dirs=Object.fromEntries(Object.entries(raw.dirs).filter(([,v])=>path(v)));
      if(Array.isArray(raw.targets))data.targets=raw.targets.filter(t=>plain(t)&&typeof t.project==='string'&&path(t.target)&&KINDS.has(t.kind)&&(t.work===null||path(t.work))).slice(0,MAX_TARGETS);
    }
  }catch{/* fehlt oder unlesbar */}
  function save(){
    try{
      mkdirSync(dirname(file),{recursive:true});
      writeFileSync(`${file}.tmp`,JSON.stringify(data));
      renameSync(`${file}.tmp`,file);
    }catch{/* nur Komfort; der Vorgang selbst ist bereits gelungen */}
  }
  return {
    /** Ausdruecklich gewaehlte Sprache oder null. */
    lang:()=>data.lang,
    setLang(lang){if(!isLang(lang)||data.lang===lang)return;data.lang=lang;save();},
    projects:()=>data.projects.map(p=>({...p,id:projectKey(p.path)})),
    rememberProject(p,name){
      data.projects=[{path:p,name},...data.projects.filter(x=>projectKey(x.path)!==projectKey(p))].slice(0,MAX_PROJECTS);
      save();
    },
    forgetProject(id){data.projects=data.projects.filter(x=>projectKey(x.path)!==id);save();},
    dir:(key)=>data.dirs[key]??null,
    setDir(key,p){if(data.dirs[key]===p)return;data.dirs={...data.dirs,[key]:p};save();},
    target:(project)=>data.targets.find(t=>t.project===project)??null,
    setTarget(project,{kind,target,work}){
      data.targets=[{project,kind,target,work:work??null},...data.targets.filter(t=>t.project!==project)].slice(0,MAX_TARGETS);
      save();
    },
  };
}
