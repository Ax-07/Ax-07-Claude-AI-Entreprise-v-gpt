import type {Edit} from './timeline.ts';

/** Les gestes réversibles sont directs ; toute nouvelle opération inconnue reste confirmée. */
export function editConfirmation(op:Edit):'direct'|'confirm'{
 switch(op.kind){
  case 'track':case 'toggle':case 'insert':case 'caption':case 'update':case 'split':case 'move-group':case 'paste':return 'direct';
  case 'delete':case 'delete-group':default:return 'confirm';
 }
}
