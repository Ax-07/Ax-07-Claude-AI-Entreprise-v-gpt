import {validateCommand,commandLabel,type Board,type Command as BasicCommand} from './model.ts';
import {extendedActions,validateExtended,extendedLabel,type ExtendedCommand} from './extended-model.ts';
export type Command=BasicCommand|ExtendedCommand;
export function isExtended(c:Command):c is ExtendedCommand{return extendedActions.some(a=>a===c.action);}
export function validateCommercial(b:Board,c:Command):Command{return isExtended(c)?validateExtended(b,c):validateCommand(b,c);}
export function commercialLabel(c:Command):string{return isExtended(c)?extendedLabel(c):commandLabel(c);}
