/** Raccourcis locaux au montage ; aucune mutation dans cette fonction. */
type Keys={key:string;ctrlKey:boolean;metaKey:boolean;shiftKey:boolean;altKey:boolean;isComposing:boolean;defaultPrevented:boolean};
export function historyShortcut(e:Keys,interactive:boolean):'undo'|'redo'|null{
 if(interactive||e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey===e.metaKey)return null;
 const key=e.key.toLowerCase();
 if(key==='z')return e.shiftKey?'redo':'undo';
 if(key==='y'&&!e.shiftKey&&e.ctrlKey)return 'redo';
 return null;
}

export type MontageShortcut='undo'|'redo'|'select-all'|'copy'|'cut'|'paste'|'delete'|'split'|'previous'|'next'|'first'|'last'|'zoom-in'|'zoom-out'|'deselect';
export function montageShortcut(e:Keys,interactive:boolean,control=false):MontageShortcut|null{
 const history=historyShortcut(e,interactive);
 if(history)return history;
 if(interactive||e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey&&e.metaKey)return null;
 const key=e.key.toLowerCase();
 if(e.ctrlKey||e.metaKey){
  if(e.shiftKey)return null;
  switch(key){case 'a':return 'select-all';case 'c':return 'copy';case 'x':return 'cut';case 'v':return 'paste';case 'b':return 'split';default:return null;}
 }
 if(control)return null;
 if(!e.shiftKey)switch(key){
  case 'delete':return 'delete';case 'arrowleft':return 'previous';case 'arrowright':return 'next';
  case 'home':return 'first';case 'end':return 'last';case 'escape':return 'deselect';case '-':return 'zoom-out';
 }
 if(key==='+')return 'zoom-in';
 return null;
}
export function transportShortcut(e:Keys,interactive:boolean):'toggle'|'pause'|'play'|null{
 if(interactive||e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return null;
 switch(e.key.toLowerCase()){
  case ' ':return 'toggle';case 'k':return 'pause';case 'l':return 'play';default:return null;
 }
}
