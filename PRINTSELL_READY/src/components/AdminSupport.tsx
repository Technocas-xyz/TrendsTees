'use client';
// Admin > Messages, Newsletter and Returns. The backend checks the permission (support.manage) and writes the audit log.
import {useState} from 'react';
import Link from 'next/link';
import {Download} from 'lucide-react';
import {getAdminMessages,setMessageStatus,getAdminNewsletter,getAdminReturns,decideReturn,imageUrl} from '@/lib/api';
import {AdminPager,LoadState,StatusPill,errMsg,label,sessionEnded,useLoad,when} from './AdminPanels';
const PER_PAGE=20;
const TABS=(names:[string,string][],status:string,setStatus:(s:string)=>void,counts?:Record<string,number>,setPage?:(n:number)=>void)=><div className="adm-tabs">{names.map(([v,n])=><button key={v} className={status===v?'active':''} onClick={()=>{setStatus(v);setPage&&setPage(1)}}>{n}{counts&&v&&' ('+(counts[v]||0)+')'}</button>)}</div>;
const pill=(s:string)=>s==='approved'||s==='replied'?'active':s==='rejected'?'disabled':s==='read'?'confirmed':'pending';

export function MessagesPanel(){
  const [status,setStatus]=useState(''),[page,setPage]=useState(1),[open,setOpen]=useState(0),[error,setError]=useState('');
  const a=useLoad(()=>getAdminMessages(status,PER_PAGE,(page-1)*PER_PAGE),'messages|'+status+'|'+page);
  const pages=a.data?Math.max(1,Math.ceil(a.data.total/PER_PAGE)):1;
  async function mark(id:number,s:'read'|'replied'){setError('');try{await setMessageStatus(id,s);a.retry()}catch(e){if(!sessionEnded(e))setError(errMsg(e))}}
  return <section className="adm-table-panel">
    {TABS([['','All'],['new','New'],['read','Read'],['replied','Replied']],status,setStatus,a.data?.counts,setPage)}
    {error&&<div className="adm-error" style={{marginBottom:12}}>{error}</div>}
    {!a.data?<LoadState error={a.error} retry={a.retry}/>:a.data.items.length===0?<div className="adm-empty">No messages here.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Date</th><th>From</th><th>Message</th><th>Status</th><th></th></tr></thead><tbody>
      {a.data.items.map(m=><tr key={m.message_id}>
        <td>{when(m.created_at)}</td>
        <td><b>{m.full_name}</b><br/><small className="adm-muted">{m.email}</small></td>
        <td style={{maxWidth:420,whiteSpace:open===m.message_id?'pre-wrap':'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{m.message}</td>
        <td><StatusPill status={pill(m.status)}/> <small className="adm-muted">{label(m.status)}</small></td>
        <td><div className="adm-rowactions">
          <button className="adm-light" onClick={()=>{const o=open===m.message_id?0:m.message_id;setOpen(o);if(o&&m.status==='new')mark(m.message_id,'read')}}>{open===m.message_id?'Close':'Read'}</button>
          <a className="adm-purple" style={{textDecoration:'none'}} href={'mailto:'+encodeURIComponent(m.email)+'?subject='+encodeURIComponent('Re: your message to PrintSteez')+'&body='+encodeURIComponent('\n\n---\n'+m.message)} onClick={()=>{if(m.status!=='replied')mark(m.message_id,'replied')}}>Reply</a>
          {m.status!=='replied'&&<button className="adm-light" onClick={()=>mark(m.message_id,'replied')}>Mark replied</button>}
        </div></td></tr>)}
    </tbody></table></div>}
    {pages>1&&<div className="adm-table-footer"><span>Page {page} of {pages}</span><AdminPager page={page} pages={pages} onPage={setPage}/></div>}
  </section>;
}

export function NewsletterPanel(){
  const [page,setPage]=useState(1),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const a=useLoad(()=>getAdminNewsletter(PER_PAGE,(page-1)*PER_PAGE),'newsletter|'+page);
  const pages=a.data?Math.max(1,Math.ceil(a.data.total/PER_PAGE)):1;
  async function exportCsv(){
    setBusy(true);setError('');
    try{
      const all=await getAdminNewsletter(20000,0);
      const q=(v:unknown)=>'"'+String(v??'').replaceAll('"','""')+'"';
      const text=[['email','status','subscribed_at','unsubscribed_at','unsubscribe_url'].join(','),...all.items.map(s=>[s.email,s.unsubscribed_at?'unsubscribed':'subscribed',s.subscribed_at,s.unsubscribed_at||'',s.unsubscribe_url].map(q).join(','))].join('\r\n');
      const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([text],{type:'text/csv'}));link.download='printsteez-newsletter.csv';link.click();URL.revokeObjectURL(link.href);
    }catch(e){if(!sessionEnded(e))setError(errMsg(e))}finally{setBusy(false)}
  }
  return <section className="adm-table-panel">
    <div className="adm-table-tools"><span className="adm-muted" style={{flex:1}}>{a.data?a.data.total+' subscribers':''}</span><button className="adm-purple" disabled={busy} onClick={exportCsv}><Download size={15}/> {busy?'Exporting…':'Export CSV'}</button></div>
    {error&&<div className="adm-error" style={{marginBottom:12}}>{error}</div>}
    {!a.data?<LoadState error={a.error} retry={a.retry}/>:a.data.items.length===0?<div className="adm-empty">No subscribers yet.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Email</th><th>Status</th><th>Subscribed</th></tr></thead><tbody>
      {a.data.items.map(s=><tr key={s.email}><td>{s.email}</td><td><StatusPill status={s.unsubscribed_at?'disabled':'active'}/> <small className="adm-muted">{s.unsubscribed_at?'Unsubscribed':'Subscribed'}</small></td><td>{when(s.subscribed_at)}</td></tr>)}
    </tbody></table></div>}
    {pages>1&&<div className="adm-table-footer"><span>Page {page} of {pages}</span><AdminPager page={page} pages={pages} onPage={setPage}/></div>}
  </section>;
}

export function ReturnsPanel(){
  const [status,setStatus]=useState('pending'),[page,setPage]=useState(1),[busy,setBusy]=useState(0),[error,setError]=useState('');
  const a=useLoad(()=>getAdminReturns(status,PER_PAGE,(page-1)*PER_PAGE),'returns|'+status+'|'+page);
  const pages=a.data?Math.max(1,Math.ceil(a.data.total/PER_PAGE)):1;
  async function decide(id:number,decision:'approved'|'rejected'){
    const note=window.prompt('Note for the customer (optional). The customer gets an email.','');
    if(note===null)return;
    setBusy(id);setError('');
    try{await decideReturn(id,decision,note.trim());a.retry()}catch(e){if(!sessionEnded(e))setError(errMsg(e))}finally{setBusy(0)}
  }
  return <section className="adm-table-panel">
    {TABS([['pending','Pending'],['approved','Approved'],['rejected','Rejected'],['','All']],status,setStatus,a.data?.counts,setPage)}
    {error&&<div className="adm-error" style={{marginBottom:12}}>{error}</div>}
    {!a.data?<LoadState error={a.error} retry={a.retry}/>:a.data.items.length===0?<div className="adm-empty">No return requests here.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Order</th><th>Items</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>
      {a.data.items.map(r=><tr key={r.return_id}>
        <td><Link className="adm-titlelink" href={'/admin/orders?order='+encodeURIComponent(r.order_public_code)}>{r.order_public_code}</Link><br/><small className="adm-muted">{r.contact_email}<br/>{when(r.created_at)}</small></td>
        <td>{r.items.map((i,n)=><div key={n}>{i.quantity} × {i.title}</div>)}</td>
        <td><b>{label(r.reason)}</b>{r.details&&<><br/><small>{r.details}</small></>}{r.photo_url&&<><br/><a className="adm-titlelink" href={imageUrl(r.photo_url)!} target="_blank" rel="noopener noreferrer">View photo</a></>}</td>
        <td><StatusPill status={pill(r.status)}/> <small className="adm-muted">{label(r.status)}</small>{r.admin_note&&<><br/><small className="adm-muted">{r.admin_note}</small></>}{r.status==='approved'&&<><br/><Link className="adm-titlelink" href={'/admin/orders?order='+encodeURIComponent(r.order_public_code)+'#refund'}>Refund this order</Link></>}</td>
        <td>{r.status==='pending'&&<div className="adm-rowactions"><button className="adm-purple" disabled={busy===r.return_id} onClick={()=>decide(r.return_id,'approved')}>Approve</button><button className="adm-light" disabled={busy===r.return_id} onClick={()=>decide(r.return_id,'rejected')}>Reject</button></div>}</td></tr>)}
    </tbody></table></div>}
    {pages>1&&<div className="adm-table-footer"><span>Page {page} of {pages}</span><AdminPager page={page} pages={pages} onPage={setPage}/></div>}
  </section>;
}
