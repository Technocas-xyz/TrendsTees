'use client';
// Admin > Discounts (promo codes + bundle/bulk rules) and Admin > Reviews. The backend checks the permissions
// (discounts.manage / reviews.manage) and writes the audit log for every change.
import {useState} from 'react';
import Link from 'next/link';
import {Plus,Pencil,X,BadgeCheck} from 'lucide-react';
import {
  getPromoCodes,createPromoCode,updatePromoCode,getDiscountRules,updateDiscountRule,
  getAdminReviews,setReviewStatus,deleteReview,
  type ApiPromo,type ApiPromoBody,type ApiDiscountRule,
} from '@/lib/api';
import {useLoad,LoadState,StatusPill,RowMenu,AdminPager,errMsg,sessionEnded,label} from './AdminPanels';

const money=(n:string|number)=>'$'+Number(n).toFixed(2);
const off=(type:string,v:string|number)=>type==='percent'?Number(v)+'%':money(v);
const day=(s:string|null)=>s?new Date(s).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):'—';
// <input type="datetime-local"> value from an ISO date and back (local time)
const toLocal=(s:string|null)=>{if(!s)return '';const d=new Date(s);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
const fromLocal=(s:string)=>s?new Date(s).toISOString():null;

function Modal({title,onClose,children}:{title:string;onClose:()=>void;children:React.ReactNode}){
  return <div className="adm-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}>
    <div className="adm-modal"><div className="adm-modalhead"><h2>{title}</h2><button onClick={onClose} aria-label="Close"><X size={20}/></button></div>{children}</div>
  </div>;
}

// ---------------------------------------------------------------- Discounts

export function DiscountsPanel(){
  const promos=useLoad(getPromoCodes,'promos'),rules=useLoad(getDiscountRules,'rules');
  const [edit,setEdit]=useState<ApiPromo|'new'|null>(null),[editRule,setEditRule]=useState<ApiDiscountRule|null>(null),[error,setError]=useState('');
  async function togglePromo(p:ApiPromo){
    setError('');
    try{const r=await updatePromoCode(p.promo_id,{...promoBody(p),status:p.status==='active'?'paused':'active'});promos.setData(l=>l&&l.map(x=>x.promo_id===r.promo_id?r:x))}
    catch(e){if(!sessionEnded(e))setError(errMsg(e))}
  }
  async function toggleRule(r:ApiDiscountRule){
    setError('');
    try{const n=await updateDiscountRule(r.discount_rule_id,{discount_value:Number(r.discount_value),rule_status:r.rule_status==='active'?'paused':'active'});rules.setData(l=>l&&l.map(x=>x.discount_rule_id===n.discount_rule_id?n:x))}
    catch(e){if(!sessionEnded(e))setError(errMsg(e))}
  }
  return <div className="adm-stack">
    {error&&<div className="adm-error">{error}</div>}
    <section className="adm-table-panel">
      <div className="adm-panel-head"><h2>Promo codes</h2><button className="adm-purple" onClick={()=>setEdit('new')}><Plus size={16}/> New promo code</button></div>
      <p className="adm-muted" style={{marginTop:0}}>A promo code never stacks with a bundle or bulk discount: the order gets the bigger one.</p>
      {!promos.data?<LoadState error={promos.error} retry={promos.retry}/>:promos.data.length===0?<div className="adm-empty">No promo codes yet.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Code</th><th>Discount</th><th>Minimum</th><th>Uses</th><th>Per email</th><th>Valid</th><th>Status</th><th></th></tr></thead><tbody>
        {promos.data.map(p=><tr key={p.promo_id}><td><b>{p.code}</b>{p.description&&<><br/><small className="adm-muted">{p.description}</small></>}</td><td>{off(p.discount_type,p.discount_value)}</td><td>{Number(p.min_subtotal)>0?money(p.min_subtotal):'—'}</td>
          <td>{p.uses_count}{p.max_uses!==null&&' / '+p.max_uses}</td><td>{p.max_uses_per_email??'Unlimited'}</td><td>{day(p.starts_at)} – {p.ends_at?day(p.ends_at):'no end'}</td><td><StatusPill status={p.status}/></td>
          <td><div className="adm-rowactions"><button className="adm-light" onClick={()=>setEdit(p)}><Pencil size={14}/> Edit</button><RowMenu name={p.code} items={[{label:p.status==='active'?'Pause':'Activate',onClick:()=>togglePromo(p)}]}/></div></td></tr>)}
      </tbody></table></div>}
    </section>
    <section className="adm-table-panel">
      <div className="adm-panel-head"><h2>Bundle and bulk discounts</h2></div>
      {!rules.data?<LoadState error={rules.error} retry={rules.retry}/>:rules.data.length===0?<div className="adm-empty">No discount rules.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Rule</th><th>Type</th><th>Condition</th><th>Discount</th><th>Status</th><th></th></tr></thead><tbody>
        {rules.data.map(r=><tr key={r.discount_rule_id}><td><b>{r.rule_name}</b></td><td>{label(r.rule_type)}</td><td>{r.rule_type==='bulk'?(r.min_total_quantity||0)+'+ items':(r.required_product_types_json||[]).map(label).join(' + ')}</td><td>{off(r.discount_type,r.discount_value)}</td><td><StatusPill status={r.rule_status}/></td>
          <td><div className="adm-rowactions"><button className="adm-light" onClick={()=>setEditRule(r)}><Pencil size={14}/> Edit</button><RowMenu name={r.rule_name} items={[{label:r.rule_status==='active'?'Pause':'Activate',onClick:()=>toggleRule(r)}]}/></div></td></tr>)}
      </tbody></table></div>}
    </section>
    {edit&&<PromoForm promo={edit==='new'?null:edit} onClose={()=>setEdit(null)} onSaved={p=>{promos.setData(l=>l?(l.some(x=>x.promo_id===p.promo_id)?l.map(x=>x.promo_id===p.promo_id?p:x):[p,...l]):[p]);setEdit(null)}}/>}
    {editRule&&<RuleForm rule={editRule} onClose={()=>setEditRule(null)} onSaved={n=>{rules.setData(l=>l&&l.map(x=>x.discount_rule_id===n.discount_rule_id?n:x));setEditRule(null)}}/>}
  </div>;
}

function promoBody(p:ApiPromo):ApiPromoBody{
  return {code:p.code,description:p.description,discount_type:p.discount_type,discount_value:Number(p.discount_value),min_subtotal:Number(p.min_subtotal),starts_at:p.starts_at,ends_at:p.ends_at,max_uses:p.max_uses,max_uses_per_email:p.max_uses_per_email,status:p.status,show_on_site:!!p.show_on_site};
}

function PromoForm({promo,onClose,onSaved}:{promo:ApiPromo|null;onClose:()=>void;onSaved:(p:ApiPromo)=>void}){
  const [f,setF]=useState({code:promo?.code||'',description:promo?.description||'',discount_type:promo?.discount_type||'percent',discount_value:promo?String(Number(promo.discount_value)):'',min_subtotal:promo?String(Number(promo.min_subtotal)):'0',starts_at:toLocal(promo?.starts_at||null),ends_at:toLocal(promo?.ends_at||null),max_uses:promo?.max_uses?String(promo.max_uses):'',max_uses_per_email:promo?.max_uses_per_email?String(promo.max_uses_per_email):'',status:promo?.status||'active',show_on_site:!!promo?.show_on_site});
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const set=(k:keyof typeof f,v:string)=>{setF(x=>({...x,[k]:v}));setError('')};
  async function save(e:React.FormEvent){
    e.preventDefault();
    const value=Number(f.discount_value);
    if(!/^[A-Za-z0-9_-]{3,40}$/.test(f.code.trim())){setError('Code: 3-40 letters, numbers, - or _.');return}
    if(!(value>0)||(f.discount_type==='percent'&&value>100)){setError(f.discount_type==='percent'?'Percent must be between 0 and 100.':'Amount must be more than 0.');return}
    const body:ApiPromoBody={code:f.code.trim().toUpperCase(),description:f.description.trim()||null,discount_type:f.discount_type as ApiPromoBody['discount_type'],discount_value:value,min_subtotal:Number(f.min_subtotal)||0,starts_at:fromLocal(f.starts_at),ends_at:fromLocal(f.ends_at),max_uses:f.max_uses?Number(f.max_uses):null,max_uses_per_email:f.max_uses_per_email?Number(f.max_uses_per_email):null,status:f.status as ApiPromoBody['status'],show_on_site:f.show_on_site};
    setBusy(true);
    try{onSaved(promo?await updatePromoCode(promo.promo_id,body):await createPromoCode(body))}
    catch(err){if(!sessionEnded(err))setError(errMsg(err))}
    finally{setBusy(false)}
  }
  return <Modal title={promo?'Edit '+promo.code:'New promo code'} onClose={onClose}>
    <form className="adm-form" onSubmit={save}>
      <div className="adm-modalgrid">
        <label>Code<input type="text" value={f.code} onChange={e=>set('code',e.target.value.toUpperCase())} disabled={!!promo} maxLength={40} required/></label>
        <label>Description<input type="text" value={f.description} onChange={e=>set('description',e.target.value)} maxLength={250}/></label>
        <label>Type<select value={f.discount_type} onChange={e=>set('discount_type',e.target.value)}><option value="percent">Percent off</option><option value="fixed_amount">Fixed amount off ($)</option></select></label>
        <label>{f.discount_type==='percent'?'Percent':'Amount ($)'}<input type="number" min="0.01" step="0.01" value={f.discount_value} onChange={e=>set('discount_value',e.target.value)} required/></label>
        <label>Minimum subtotal ($)<input type="number" min="0" step="0.01" value={f.min_subtotal} onChange={e=>set('min_subtotal',e.target.value)}/></label>
        <label>Status<select value={f.status} onChange={e=>set('status',e.target.value)}><option value="active">Active</option><option value="paused">Paused</option></select></label>
        <label>Starts<input type="datetime-local" value={f.starts_at} onChange={e=>set('starts_at',e.target.value)}/></label>
        <label>Ends (empty = no end)<input type="datetime-local" value={f.ends_at} onChange={e=>set('ends_at',e.target.value)}/></label>
        <label>Max uses (empty = unlimited)<input type="number" min="1" step="1" value={f.max_uses} onChange={e=>set('max_uses',e.target.value)}/></label>
        <label>Max uses per email<input type="number" min="1" step="1" value={f.max_uses_per_email} onChange={e=>set('max_uses_per_email',e.target.value)}/></label>
        <label style={{flexDirection:'row',alignItems:'center',gap:8}}><input type="checkbox" checked={f.show_on_site} onChange={e=>setF(x=>({...x,show_on_site:e.target.checked}))}/>Show on website (deals bar)</label>
      </div>
      {error&&<div className="adm-error">{error}</div>}
      <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={busy}>{busy?'Saving…':'Save'}</button></div>
    </form>
  </Modal>;
}

function RuleForm({rule,onClose,onSaved}:{rule:ApiDiscountRule;onClose:()=>void;onSaved:(r:ApiDiscountRule)=>void}){
  const [value,setValue]=useState(String(Number(rule.discount_value))),[status,setStatus]=useState(rule.rule_status==='active'?'active':'paused'),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function save(e:React.FormEvent){
    e.preventDefault();
    const v=Number(value);
    if(!(v>0)||(rule.discount_type==='percent'&&v>100)){setError('Enter a valid discount value.');return}
    setBusy(true);setError('');
    try{onSaved(await updateDiscountRule(rule.discount_rule_id,{discount_value:v,rule_status:status}))}
    catch(err){if(!sessionEnded(err))setError(errMsg(err))}
    finally{setBusy(false)}
  }
  return <Modal title={'Edit '+rule.rule_name} onClose={onClose}>
    <form className="adm-form" onSubmit={save}>
      <div className="adm-modalgrid">
        <label>{rule.discount_type==='percent'?'Percent':'Amount ($)'}<input type="number" min="0.01" step="0.01" value={value} onChange={e=>setValue(e.target.value)} required/></label>
        <label>Status<select value={status} onChange={e=>setStatus(e.target.value)}><option value="active">Active</option><option value="paused">Paused</option></select></label>
      </div>
      {error&&<div className="adm-error">{error}</div>}
      <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={busy}>{busy?'Saving…':'Save'}</button></div>
    </form>
  </Modal>;
}

// ---------------------------------------------------------------- Reviews

const REVIEW_TABS:[string,string][]=[['pending','Pending'],['approved','Approved'],['hidden','Hidden'],['','All']];
const PER_PAGE=20;

export function ReviewsPanel(){
  const [status,setStatus]=useState('pending'),[page,setPage]=useState(1),[busy,setBusy]=useState(0),[error,setError]=useState('');
  const a=useLoad(()=>getAdminReviews(status,PER_PAGE,(page-1)*PER_PAGE),'reviews|'+status+'|'+page);
  const pages=a.data?Math.max(1,Math.ceil(a.data.total/PER_PAGE)):1;
  async function run(id:number,job:()=>Promise<unknown>){
    setBusy(id);setError('');
    try{await job();a.retry()}catch(e){if(!sessionEnded(e))setError(errMsg(e))}finally{setBusy(0)}
  }
  return <section className="adm-table-panel">
    <div className="adm-tabs">{REVIEW_TABS.map(([v,n])=><button key={v} className={status===v?'active':''} onClick={()=>{setStatus(v);setPage(1)}}>{n}{a.data&&v&&' ('+(a.data.counts[v]||0)+')'}</button>)}</div>
    {error&&<div className="adm-error" style={{marginBottom:12}}>{error}</div>}
    {!a.data?<LoadState error={a.error} retry={a.retry}/>:a.data.items.length===0?<div className="adm-empty">No reviews here.</div>:<div className="adm-scroll"><table className="adm-table adm-reviews"><thead><tr><th>Design</th><th>Rating</th><th>Review</th><th>Reviewer</th><th>Date</th><th>Status</th><th></th></tr></thead><tbody>
      {a.data.items.map(r=><tr key={r.review_id}>
        <td className="adm-ell" style={{maxWidth:180}}><Link className="adm-titlelink" href={'/designs/'+r.public_design_code} target="_blank" title={r.design_title}>{r.design_title}</Link></td>
        <td><span className="adm-stars" aria-label={r.rating+' out of 5'}>{'★'.repeat(r.rating)}<i>{'★'.repeat(5-r.rating)}</i></span></td>
        <td className="adm-reviewtext"><b>{r.title||'—'}</b>{r.body&&<small title={r.body}>{r.body}</small>}</td>
        <td><b>{r.reviewer_name}</b><br/><small className="adm-muted">{r.reviewer_email}</small>{r.verified_purchase&&<><br/><span className="adm-verified"><BadgeCheck size={13}/> Verified</span></>}</td>
        <td>{day(r.created_at)}</td><td><StatusPill status={r.status==='hidden'?'disabled':r.status==='approved'?'active':'pending'}/></td>
        <td><div className="adm-rowactions">
          {r.status!=='approved'?<button className="adm-purple" disabled={busy===r.review_id} onClick={()=>run(r.review_id,()=>setReviewStatus(r.review_id,'approved'))}>Approve</button>:<button className="adm-light" disabled={busy===r.review_id} onClick={()=>run(r.review_id,()=>setReviewStatus(r.review_id,'hidden'))}>Hide</button>}
          <RowMenu name={'review '+r.review_id} disabled={busy===r.review_id} items={[...(r.status==='pending'?[{label:'Hide',onClick:()=>run(r.review_id,()=>setReviewStatus(r.review_id,'hidden'))}]:[]),{label:'Delete',danger:true,onClick:()=>{if(window.confirm('Delete this review? This cannot be undone.'))run(r.review_id,()=>deleteReview(r.review_id))}}]}/>
        </div></td></tr>)}
    </tbody></table></div>}
    {pages>1&&<div className="adm-table-footer"><span>Page {page} of {pages}</span><AdminPager page={page} pages={pages} onPage={setPage}/></div>}
  </section>;
}
