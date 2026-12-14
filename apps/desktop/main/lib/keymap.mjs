// Pure keyboard policy; persistence + localized UI handled by the product.
// A context set is explicit: global overlaps every context, named contexts only
// overlap if the app declares that they can be active together.
const contexts=new Set(['global','review','editor']);
const mods=['Ctrl','Alt','Shift','Meta'];
const codePattern=/^(Key[A-Z]|Digit[0-9]|F(?:[1-9]|1[0-2])|Arrow(?:Up|Down|Left|Right)|Space|Enter|Escape|Home|End|PageUp|PageDown|Backspace|Delete|Tab)$/;
const reserved=new Set(['Alt+F4','Alt+Tab','Alt+Shift+Tab','Alt+Space','Alt+Escape','Alt+ArrowLeft','Alt+ArrowRight','Ctrl+Tab','Ctrl+Shift+Tab','Ctrl+KeyP','Ctrl+KeyS','Ctrl+KeyO','Ctrl+KeyF','Ctrl+KeyN','Ctrl+KeyT','Ctrl+Shift+Escape','Ctrl+Alt+Delete','Ctrl+Escape','Meta+KeyL','Meta+KeyD','Meta+Tab','Ctrl+KeyW','Ctrl+KeyR','Ctrl+Shift+KeyI','F5','F11','F12','Tab','Shift+Tab']);
const overlap=(a,b)=>a==='global'||b==='global'||a===b;
function chord(code,modifiers){return [...mods.filter(m=>modifiers.includes(m)),code].join('+');}
export function validateKeymap(bindings,actions){
  if(!Array.isArray(bindings)||bindings.length>128||!Array.isArray(actions))throw new Error('BAD_KEYMAP');
  const valid=new Set(actions);const result=[];
  for(const b of bindings){
    if(!b||Object.keys(b).sort().join(',')!=='action,code,context,modifiers'||!contexts.has(b.context)||typeof b.code!=='string'||!codePattern.test(b.code)||!Array.isArray(b.modifiers)||new Set(b.modifiers).size!==b.modifiers.length||b.modifiers.some(m=>!mods.includes(m))||!valid.has(b.action))throw new Error('BAD_BINDING');
    const key=chord(b.code,b.modifiers);
    if(reserved.has(key)||b.modifiers.includes('Meta'))throw new Error('RESERVED_SHORTCUT');
    if(result.some(r=>r.key===key&&overlap(r.context,b.context)))throw new Error('SHORTCUT_CONFLICT');
    result.push({...b,modifiers:mods.filter(m=>b.modifiers.includes(m)),key});
  }
  return result;
}
function editable(event){
  const path=typeof event.composedPath==='function'?event.composedPath():[event.target];
  return path.some(t=>t&&(t.isContentEditable||['INPUT','TEXTAREA','SELECT','BUTTON'].includes(t.tagName)||['textbox','combobox','slider','spinbutton'].includes(t.getAttribute?.('role'))));
}
export function matchShortcut(event,activeContext,validated,{modalOpen=false}={}){
  if(modalOpen||event.defaultPrevented||event.isComposing||event.repeat||editable(event)||!contexts.has(activeContext))return null;
  const modifiers=[event.ctrlKey&&'Ctrl',event.altKey&&'Alt',event.shiftKey&&'Shift',event.metaKey&&'Meta'].filter(Boolean);
  if(event.getModifierState?.('AltGraph'))return null;
  const key=chord(event.code,modifiers);
  return validated.find(b=>b.key===key&&(b.context===activeContext||b.context==='global'))?.action??null;
}
