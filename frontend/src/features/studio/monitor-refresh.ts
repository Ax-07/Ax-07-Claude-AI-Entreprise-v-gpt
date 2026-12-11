import type {MonitorSession,MonitorStatus} from '../../api/studio.ts';

export type ConfirmedEdit={projectId:string;from:number;to:number};
export type RefreshTarget=ConfirmedEdit&{sessionId:string};
export type ObservedSession=Pick<MonitorSession,'id'|'project_id'|'revision'>;
export function refreshTarget(edit:ConfirmedEdit,previous:ObservedSession|null):RefreshTarget|null{
 if(!previous||edit.to!==edit.from+1||previous.project_id!==edit.projectId||previous.revision!==edit.from)return null;
 return {...edit,sessionId:previous.id};
}
export function refreshDecision(target:RefreshTarget,status:MonitorStatus|null,projectId:string,revision:number,disabled:boolean):'wait'|'open'|'done'|'stop'{
 if(projectId!==target.projectId||revision!==target.to)return 'stop';
 if(!status)return 'wait';
 if(!status.enabled)return 'stop';
 const s=status.session;
 // Une rotation de session, un autre projet ou un autre lecteur ne sont jamais repris.
 if(!s||s.project_id!==target.projectId||s.blocked)return 'stop';
 if(s.id!==target.sessionId)return s.revision===target.to&&s.active?'done':'stop';
 if(s.revision!==target.from)return 'stop';
 if(disabled||status.busy||s.active)return 'wait';
 return ['stale','closed','error'].includes(s.state)?'open':'stop';
}
