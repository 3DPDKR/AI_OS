import {test} from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
const require=createRequire(process.env.NEXION_DOM_PACKAGE+'/package.json');
const {parseHTML}=require('linkedom');
const bundle=await readFile(new URL('../assets/app.js',import.meta.url),'utf8');
const prefix=bundle.slice(0,bundle.indexOf('var '));
const helper=bundle.slice(bundle.indexOf('// Recovery view runs'),bundle.indexOf('nxInstallAccountLink();$o();'));
async function harness({hash='#type=recovery',authenticated=true,linkError=null,saveError=null}={}){
 const {document}=parseHTML('<html><body><header class="header-actions"></header><main><section id="home" class="panel-view active"></section></main></body></html>');
 let calls=[];const storage=new Map();
 const auth={getSession:async()=>({data:{session:authenticated?{}:null}}),getUser:async()=>({data:{user:authenticated?{id:'fixture-user'}:null}}),updateUser:async args=>{calls.push(args);return {error:saveError}},resetPasswordForEmail:async()=>({error:null})};
 const context=vm.createContext({document,URLSearchParams,TextEncoder,location:{hash:linkError?'#error_description=Expired':hash,search:'',pathname:'/AI_OS/',origin:'https://3dpdkr.github.io'},history:{replaceState(){}},sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},R:{auth},ae(){}});
 vm.runInContext(prefix+helper+';globalThis.api={show:nxShowRecovery,check:nxCheckRecovery,save:nxSavePassword,pending:()=>nxRecoveryPending};',context);
 context.api.show();await context.api.check();
 const form=document.querySelector('#nx-password-form');
 const save=async(p,c=p)=>{form.querySelector('[name=newPassword]').value=p;form.querySelector('[name=confirmPassword]').value=c;await context.api.save({preventDefault(){},currentTarget:form});};
 return {document,calls,context,form,save};
}
test('recovery opens the password form instead of logged-in home',async()=>{const h=await harness();assert.equal(h.context.api.pending(),true);assert.equal(h.document.querySelector('.panel-view.active').id,'nx-reset-password');assert.equal(h.form.querySelector('button').disabled,false);});
test('recovery mode remains after hash is consumed and page reloads',async()=>{const h=await harness();h.context.location.hash='';vm.runInContext("nxRecoveryPending=sessionStorage.getItem('nexion-github-recovery')==='true'",h.context);assert.equal(h.context.api.pending(),true);});
test('missing session and expired links cannot submit',async()=>{for(const options of [{authenticated:false},{linkError:true}]){const h=await harness(options);assert.equal(h.form.querySelector('button').disabled,true);assert.equal(h.calls.length,0);}});
test('mismatching passwords never invoke updateUser',async()=>{const h=await harness();await h.save('fixture-password','different-password');assert.equal(h.calls.length,0);assert.match(h.form.querySelector('output').textContent,/일치/);});
test('verified session submits password to existing Supabase auth and shows success',async()=>{const h=await harness();await h.save('fixture-password');assert.equal(h.calls.length,1);assert.equal(h.calls[0].password,'fixture-password');assert.match(h.form.querySelector('output').textContent,/저장했습니다/);assert.equal(h.form.querySelector('[name=newPassword]').value,'');});
test('server rejection preserves the form and reports failure',async()=>{const h=await harness({saveError:new Error('Password policy rejected')});await h.save('fixture-password');assert.match(h.form.querySelector('output').textContent,/policy rejected/);assert.equal(h.form.querySelector('button').disabled,false);});
test('expired session cannot update credentials even if a submit is triggered',async()=>{const h=await harness({authenticated:false});await h.save('fixture-password');assert.equal(h.calls.length,0);});
