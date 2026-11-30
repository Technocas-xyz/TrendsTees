'use client';
// Reviews on the design page: average + star breakdown, approved reviews (paged), and a "Write a review" form.
// New reviews are 'pending' until an admin approves them.
import {useEffect,useState} from 'react';
import {BadgeCheck,Star} from 'lucide-react';
import {getMe,getReviews,submitReview,type ApiReview} from '@/lib/api';
import {useApi} from '@/components/home/useApi';
import {errText} from './ShopBits';

const STAR='M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z';
const PER_PAGE=5;

export function Stars({value,size=14}:{value:number;size?:number}){
  const filled=Math.round(Math.min(5,Math.max(0,value)));
  return <span className="sh-starrow" aria-hidden="true">{[1,2,3,4,5].map(i=><svg key={i} width={size} height={size} viewBox="0 0 24 24"><path d={STAR} fill={i<=filled?'#F59E0B':'#E5E7EB'}/></svg>)}</span>;
}

export function Reviews({code,openForm=false}:{code:string;openForm?:boolean}){
  const [shown,setShown]=useState(PER_PAGE),[extra,setExtra]=useState<ApiReview[]>([]),[more,setMore]=useState(false);
  const a=useApi(()=>getReviews(code,PER_PAGE,0),'reviews|'+code);
  const [writing,setWriting]=useState(openForm);
  useEffect(()=>{setExtra([]);setShown(PER_PAGE)},[code]);
  useEffect(()=>{if(typeof window!=='undefined'&&window.location.hash==='#write-review')setWriting(true)},[]);
  const r=a.data;
  async function loadMore(){
    if(!r)return;
    setMore(true);
    try{const next=await getReviews(code,PER_PAGE,shown);setExtra(x=>[...x,...next.items]);setShown(s=>s+PER_PAGE)}catch{}
    finally{setMore(false)}
  }
  const items=r?[...r.items,...extra]:[];
  return <section className="sh-reviews" id="reviews" aria-labelledby="sh-reviews-title">
    <div className="sh-reviews-head"><h2 id="sh-reviews-title">Customer Reviews</h2>
      {!writing&&<button type="button" className="ps-btn ps-btn-purple" onClick={()=>setWriting(true)}>Write a review</button>}</div>
    {!r?(a.error?<p className="error">{a.error}</p>:<p className="sh-muted">Loading reviews…</p>):<div className="sh-reviews-grid">
      <div className="sh-rv-summary">
        <div className="sh-rv-avg"><strong>{r.count?r.average.toFixed(1):'–'}</strong><div><Stars value={r.average} size={18}/><small>{r.count} {r.count===1?'review':'reviews'}</small></div></div>
        <ul className="sh-rv-bars">{[5,4,3,2,1].map(s=>{const n=r.breakdown[String(s)]||0;return <li key={s}><span>{s} <Star size={12} fill="#F59E0B" color="#F59E0B" aria-hidden="true"/></span><span className="sh-rv-track" role="img" aria-label={n+' reviews with '+s+' stars'}><i style={{width:(r.count?n/r.count*100:0)+'%'}}/></span><span>{n}</span></li>})}</ul>
      </div>
      <div className="sh-rv-list">
        {writing&&<ReviewForm code={code} onClose={()=>setWriting(false)}/>}
        {items.length===0?<p className="sh-muted">No reviews yet. Be the first to review this design.</p>:<ul>{items.map(x=><li key={x.review_id} className="sh-rv">
          <div className="sh-rv-top"><Stars value={x.rating}/><b>{x.title||''}</b></div>
          {x.body&&<p>{x.body}</p>}
          <small>{x.name} · {new Date(x.created_at).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})}{x.verified_purchase&&<span className="sh-rv-verified"><BadgeCheck size={14} aria-hidden="true"/> Verified purchase</span>}</small>
        </li>)}</ul>}
        {items.length<r.count&&<button type="button" className="sh-outline-btn" disabled={more} onClick={loadMore}>{more?'Loading…':'Show more reviews'}</button>}
      </div>
    </div>}
  </section>;
}

function ReviewForm({code,onClose}:{code:string;onClose:()=>void}){
  const [rating,setRating]=useState(0),[hover,setHover]=useState(0),[name,setName]=useState(''),[email,setEmail]=useState(''),[title,setTitle]=useState(''),[body,setBody]=useState('');
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState(false);
  useEffect(()=>{getMe().then(u=>{if(u){setName(n=>n||u.full_name);setEmail(e=>e||u.email)}}).catch(()=>{})},[]);
  async function send(e:React.FormEvent){
    e.preventDefault();
    if(rating<1){setError('Please choose a star rating.');return}
    if(!name.trim()||!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())){setError('Please enter your name and a valid email.');return}
    setBusy(true);setError('');
    try{await submitReview(code,{name:name.trim(),email:email.trim(),rating,title:title.trim()||undefined,body:body.trim()||undefined});setDone(true)}
    catch(err){setError(errText(err))}
    finally{setBusy(false)}
  }
  if(done)return <div className="sh-rv-form done" role="status"><p><b>Thanks! Your review will appear after approval.</b></p><button type="button" className="sh-link" onClick={onClose}>Close</button></div>;
  return <form className="sh-rv-form" id="write-review" onSubmit={send} noValidate>
    <h3>Write a review</h3>
    <div className="sh-rv-pick" role="radiogroup" aria-label="Rating" onMouseLeave={()=>setHover(0)}>{[1,2,3,4,5].map(s=><button key={s} type="button" role="radio" aria-checked={rating===s} aria-label={s+(s===1?' star':' stars')} onMouseEnter={()=>setHover(s)} onClick={()=>{setRating(s);setError('')}}><svg width="28" height="28" viewBox="0 0 24 24" aria-hidden="true"><path d={STAR} fill={s<=(hover||rating)?'#F59E0B':'#E5E7EB'}/></svg></button>)}</div>
    <div className="sh-grid">
      <label className="sh-field">Name <i aria-hidden="true">*</i><span className="sh-input"><input value={name} onChange={e=>setName(e.target.value)} maxLength={80} autoComplete="name" required/></span></label>
      <label className="sh-field">Email <i aria-hidden="true">*</i><span className="sh-input"><input type="email" value={email} onChange={e=>setEmail(e.target.value)} maxLength={320} autoComplete="email" required/></span><small className="sh-muted">Not shown publicly.</small></label>
      <label className="sh-field wide">Title<span className="sh-input"><input value={title} onChange={e=>setTitle(e.target.value)} maxLength={120}/></span></label>
      <label className="sh-field wide">Review<span className="sh-input sh-textarea"><textarea value={body} onChange={e=>setBody(e.target.value)} maxLength={2000} rows={4}/></span></label>
    </div>
    {error&&<p className="error" role="alert">{error}</p>}
    <div className="sh-rv-actions"><button type="submit" className="ps-btn ps-btn-purple" disabled={busy}>{busy?'Sending…':'Submit review'}</button><button type="button" className="sh-link" onClick={onClose}>Cancel</button></div>
  </form>;
}
