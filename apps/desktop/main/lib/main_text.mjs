// Texte des Main-Prozesses in beiden Sprachen und die Wahl der Startsprache.
// Der Renderer hat eigene Woerterbuecher und wird getrennt gebuendelt.
const TEXT={
  de:{
    dialogCreate:'Neues Projektverzeichnis wählen',
    dialogOpen:'Projektverzeichnis öffnen',
    dialogFiles:'Quellen auswählen',
    dialogFolder:'Ordner auswählen',
    dialogTarget:'Ziel wählen',
    filterMedia:'Audio/Video',
    column:'Spalte {n}',
  },
  en:{
    dialogCreate:'Choose a folder for the new project',
    dialogOpen:'Open project folder',
    dialogFiles:'Choose sources',
    dialogFolder:'Choose folders',
    dialogTarget:'Choose target',
    filterMedia:'Audio/Video',
    column:'Column {n}',
  },
};
let current='en';

export const isLang=(v)=>v==='en'||v==='de';
export const mainLang=()=>current;
export function setMainLang(lang){if(isLang(lang))current=lang;}
export function mainText(key,vars={}){
  return TEXT[current][key].replace(/\{(\w+)\}/g,(m,name)=>name in vars?String(vars[name]):m);
}

/**
 * Startsprache: FOLEY_LANG, dann die gespeicherte Wahl, dann das Betriebssystem.
 * Deutsch nur, wenn dessen erste Sprache Deutsch ist; sonst immer Englisch.
 */
export function startLanguage({env,stored,preferred,locale}={}){
  if(isLang(env))return env;
  if(isLang(stored))return stored;
  const system=Array.isArray(preferred)&&preferred.length?preferred[0]:locale;
  return typeof system==='string'&&/^de(?:[-_]|$)/i.test(system)?'de':'en';
}
