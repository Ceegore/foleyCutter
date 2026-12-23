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
    toolsNeeded:'FFmpeg wird benötigt',
    toolsNeededDetail:'Foley Sound Studio liest Video- und Audiodateien mit FFmpeg. FFmpeg ist ein eigenes Programm und nicht Teil dieser Anwendung.\n\nIst FFmpeg schon installiert: „Ordner wählen …“ und den Ordner mit ffmpeg.exe und ffprobe.exe angeben.\n\nSonst installieren, zum Beispiel in einem Terminal mit\n\n    winget install Gyan.FFmpeg\n\noder einen Windows-Build von ffmpeg.org herunterladen und entpacken. Danach „Erneut suchen“.',
    toolsGone:'FFmpeg liegt nicht mehr dort, wo es zuletzt war.',
    toolsNotFound:'FFmpeg wurde an den üblichen Orten nicht gefunden.',
    toolsNotInFolder:'In diesem Ordner liegen ffmpeg.exe und ffprobe.exe nicht nebeneinander:\n{dir}',
    toolsRefused:'Diese Dateien lassen sich nicht verwenden ({code}):\n{dir}',
    toolsChanged:'FFmpeg hat sich geändert',
    toolsChangedDetail:'Die FFmpeg-Dateien in\n{dir}\nsind nicht mehr die, die diese Anwendung eingetragen hat, zum Beispiel nach einem Update.\n\nJeder Clip hält fest, mit welchem FFmpeg er gelesen wurde. Die jetzt vorhandenen Dateien verwenden?',
    toolsUse:'Verwenden',
    toolsChoose:'Ordner wählen …',
    toolsRetry:'Erneut suchen',
    toolsQuit:'Beenden',
    toolsPick:'Ordner mit ffmpeg.exe und ffprobe.exe',
    toolsBusy:'FFmpeg wird geprüft …',
  },
  en:{
    dialogCreate:'Choose a folder for the new project',
    dialogOpen:'Open project folder',
    dialogFiles:'Choose sources',
    dialogFolder:'Choose folders',
    dialogTarget:'Choose target',
    filterMedia:'Audio/Video',
    column:'Column {n}',
    toolsNeeded:'FFmpeg is needed',
    toolsNeededDetail:'Foley Sound Studio reads video and audio files with FFmpeg. FFmpeg is a separate program and not part of this app.\n\nIf FFmpeg is already installed, click "Choose folder…" and pick the folder that contains ffmpeg.exe and ffprobe.exe.\n\nOtherwise install it, for example in a terminal with\n\n    winget install Gyan.FFmpeg\n\nor download a Windows build from ffmpeg.org and unpack it. Then click "Search again".',
    toolsGone:'FFmpeg is no longer where it was last time.',
    toolsNotFound:'FFmpeg was not found in the usual places.',
    toolsNotInFolder:'This folder does not contain ffmpeg.exe and ffprobe.exe side by side:\n{dir}',
    toolsRefused:'These files cannot be used ({code}):\n{dir}',
    toolsChanged:'FFmpeg has changed',
    toolsChangedDetail:'The FFmpeg files in\n{dir}\nare no longer the ones this app registered, for example after an update.\n\nEvery clip records which FFmpeg read it. Use the files that are there now?',
    toolsUse:'Use them',
    toolsChoose:'Choose folder…',
    toolsRetry:'Search again',
    toolsQuit:'Quit',
    toolsPick:'Folder with ffmpeg.exe and ffprobe.exe',
    toolsBusy:'Checking FFmpeg…',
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
