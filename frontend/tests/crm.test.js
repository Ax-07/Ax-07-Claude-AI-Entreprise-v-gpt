import assert from 'node:assert/strict';
import test from 'node:test';
import {parseContact,parseOrganization,parsePage,defaultContacts,defaultOrgs,prepareContact,contactDraft,emptyDraft,prepareArchive,prepareOpposition,prepareTags,prepareOrganization} from '../src/features/crm/model.ts';
import {getContacts,getOrganizations,executeCrm} from '../src/api/crm.ts';
import {crmMutationOptions} from '../src/features/crm/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const raw={id:1,revision:2,email:'fixture@example.invalid',name:'Fixture',first_name:'Test',function:'',phone:'',sector:'',kind:'prospect',status:'nouveau',source:'owner',organization_id:null,organization_name:'',organization_archived:false,archived:0,opposed:false,tags:['test'],notes:'not projected'};
const org={id:2,revision:1,name:'Fixture',kind:'entreprise',sector:'',website:'',professional_address:'',archived:0,active_contacts:0};
const c=parseContact(raw);
const res=(body,status=200)=>new Response(JSON.stringify(body),{status});
const page=(rows)=>({rows,page:1,size:25,total:rows.length,has_next:false});
test('projection et pagination strictes, états réels et faux non confondus',()=>{
  assert.equal(c.archived,false);assert.equal(c.notes,undefined);assert.equal(parseContact({...raw,opposed:'false'}),null);
  assert.equal(parseOrganization(org).archived,false);
  assert.deepEqual(parsePage(page([raw]),defaultContacts,parseContact).rows,[c]);
  assert.equal(parsePage({...page([raw]),total:90},defaultContacts,parseContact),null);
  assert.equal(parsePage(page([raw,raw]),defaultContacts,parseContact),null);
});
test('pagination SQL via POST de lecture, mode owner exigé, CSRF et filtres exacts',async()=>{
  for(const [get,options,rows] of [[getContacts,{...defaultContacts,query:'test',opposed:'yes'},[raw]],[getOrganizations,defaultOrgs,[org]]]){
    let n=0;const out=await get(options,{fetcher:async(url,opts)=>{
      assert.equal(url,'/api/business/crm');assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');
      if(++n===1){assert.equal(opts.method,'GET');return res({mode:'owner'});}
      assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),{action:'page',options});return res(page(rows));
    }});assert.equal(out.total,1);assert.equal(n,2);
  }
  let n=0;await assert.rejects(getContacts(defaultContacts,{fetcher:async()=>{n++;return res({mode:'demo'});}}),ApiError);assert.equal(n,1);
});
test('écritures minimales, révision, identité immuable et opposition',()=>{
  const d=contactDraft(c);d.email='other@example.invalid';d.name='New';
  const update=prepareContact(d,c);assert.equal(update.revision,2);assert.equal(update.email,undefined);assert.equal(update.organization_id,undefined);
  assert.equal(prepareContact({...emptyDraft(),email:'A@EXAMPLE.INVALID'}).email,'a@example.invalid');
  assert.throws(()=>prepareContact({...emptyDraft(),email:'invalid'}));
  assert.throws(()=>prepareContact(d,{...c,archived:true}));
  assert.deepEqual(prepareTags(c,'one, two'),{action:'tags',id:1,revision:2,tags:['one','two']});
  assert.deepEqual(prepareArchive(c),{action:'archive',id:1,revision:2});
  assert.deepEqual(prepareOpposition(c),{action:'suppress',email:c.email});
  assert.throws(()=>prepareOpposition({...c,opposed:true}));
  assert.equal(prepareOrganization('Fixture','entreprise','').action,'organization_create');
});
test('contrats de réponse CRM sans ok générique, échecs et mode démo',async()=>{
  const cmds=[[prepareContact({...emptyDraft(),email:c.email}),{id:2}],[prepareContact(contactDraft(c),c),{revision:3}],[prepareTags(c,'test'),{revision:3}],[prepareArchive(c),{ok:true}],[prepareOpposition(c),{ok:true}],[prepareOrganization('Fixture','entreprise',''),{id:3}],[{action:'project_legacy'},{count:0}]];
  for(const [cmd,result] of cmds){let n=0;assert.ok(await executeCrm(cmd,{fetcher:async(url,opts)=>{if(++n===1)return res({mode:'owner'});assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),cmd);return res(result);}}));assert.equal(n,2);}
  let n=0;await assert.rejects(executeCrm(prepareArchive(c),{fetcher:async()=>{n++;return res({mode:'demo'});}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(executeCrm(prepareArchive(c),{fetcher:async()=>++n===1?res({mode:'owner'}):res({},500)}),UncertainWriteError);assert.equal(n,2);
  n=0;await assert.rejects(executeCrm(prepareArchive(c),{fetcher:async()=>++n===1?res({mode:'owner'}):res({},409)}),ApiError);
  const opts=crmMutationOptions();assert.equal(opts.retry,false);assert.equal(opts.networkMode,'always');assert.equal(opts.gcTime,0);
});
