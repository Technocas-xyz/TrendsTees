'use client';
// Return / exchange request on a delivered order (within 30 days). Used on Track Order and in the account order page.
import {useState} from 'react';
import {createReturn,type ApiTrackedOrder} from '@/lib/api';
const REASONS:[string,string][]=[['misprint','Misprint'],['defect','Defect'],['wrong_size','Wrong size'],['other','Other']];
const box:React.CSSProperties={background:'#fff',border:'1px solid #e5e7eb',borderRadius:12,padding:20,margin:'16px 0'};
const field:React.CSSProperties={display:'block',margin:'12px 0 4px',fontWeight:600};
const input:React.CSSProperties={width:'100%',padding:'9px 10px',border:'1px solid #d1d5db',borderRadius:8,font:'inherit'};
export function ReturnForm({order,email}:{order:ApiTrackedOrder;email:string}){
  const [open,setOpen]=useState(false),[done,setDone]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [qty,setQty]=useState<Record<number,number>>({}),[reason,setReason]=useState('misprint'),[details,setDetails]=useState(''),[photo,setPhoto]=useState<File|null>(null);
  const status=done?'pending':order.return_status;
  if(status)return <section style={box}><h2 style={{marginTop:0}}>Return request</h2><p style={{margin:0}}>{status==='pending'?'Your return request was received. We will email you soon.':status==='approved'?'Your return request was approved. Check your email for the next steps.':'Your return request was not approved. Check your email for details.'}</p></section>;
  if(!order.can_return)return null;
  if(!open)return <section style={box}><h2 style={{marginTop:0}}>Need to return something?</h2><p>You can request a return or exchange within 30 days of delivery.</p><button type="button" className="ps-btn ps-btn-purple" onClick={()=>setOpen(true)}>Request a return</button></section>;
  async function submit(e:React.FormEvent){
    e.preventDefault();
    const chosen=Object.entries(qty).filter(([,q])=>q>0).map(([id,q])=>({order_item_id:Number(id),quantity:q}));
    if(!chosen.length){setError('Please choose at least one item.');return}
    const form=new FormData();
    form.append('order_code',order.order_public_code);form.append('email',email);form.append('reason',reason);form.append('details',details.trim());form.append('items',JSON.stringify(chosen));
    if(photo)form.append('photo',photo);
    setBusy(true);setError('');
    try{await createReturn(form);setDone(true)}catch(err){setError(err instanceof Error?err.message:'Something went wrong. Try again.')}finally{setBusy(false)}
  }
  return <section style={box}><h2 style={{marginTop:0}}>Request a return</h2>
    <form onSubmit={submit}>
      <b>Items</b>
      {order.items.filter(i=>i.order_item_id).map(i=><div key={i.order_item_id} style={{display:'flex',gap:10,alignItems:'center',margin:'8px 0'}}>
        <select aria-label={'Quantity to return: '+i.title} value={qty[i.order_item_id!]||0} onChange={e=>setQty(q=>({...q,[i.order_item_id!]:Number(e.target.value)}))} style={{...input,width:70}}>{Array.from({length:i.quantity+1},(_,n)=><option key={n} value={n}>{n}</option>)}</select>
        <span>{i.title}{i.size_code?' · '+i.size_code:''} (bought {i.quantity})</span></div>)}
      <label style={field}>Reason<select value={reason} onChange={e=>setReason(e.target.value)} style={input}>{REASONS.map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></label>
      <label style={field}>Details (optional)<textarea value={details} onChange={e=>setDetails(e.target.value)} rows={3} maxLength={1000} style={input}/></label>
      <label style={field}>Photo (optional, PNG/JPG/WEBP up to 5 MB)<input type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)}/></label>
      {error&&<p className="error" role="alert">{error}</p>}
      <div style={{display:'flex',gap:10,marginTop:14}}><button type="submit" className="ps-btn ps-btn-purple" disabled={busy}>{busy?'Sending…':'Send request'}</button><button type="button" className="ps-btn" onClick={()=>setOpen(false)}>Cancel</button></div>
    </form></section>;
}
