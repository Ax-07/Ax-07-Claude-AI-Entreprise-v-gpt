/** Raccourcis locaux au montage ; aucune mutation dans cette fonction. */
type Keys={key:string;ctrlKey:boolean;metaKey:boolean;shiftKey:boolean;altKey:boolean;isComposing:boolean;defaultPrevented:boolean};
export function historyShortcut(e:Keys,interactive:boolean):'undo'|'redo'|null{
 if(interactive||e.defaultPrevented||e.isComposing||e.altKey||e.ctrlKey===e.metaKey)return null;
 const key=e.key.toLowerCase();
 if(key==='z')return e.shiftKey?'redo':'undo';
 if(key==='y'&&!e.shiftKey&&e.ctrlKey)return 'redo';
 return null;
}
