'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {Check,Shirt,Tag} from 'lucide-react';
import {ApiError,getCartQuote,savePromo,savedPromo,type ApiCartQuote} from '@/lib/api';

export const money=(n:number|string)=>'$'+Number(n).toFixed(2);
export const errText=(e:unknown)=>e instanceof Error?e.message:String(e);

// Relative brightness 0..1 of "#rrggbb" (null when not a hex color)
function brightness(hex:string|null|undefined){
  const m=/^#?([0-9a-f]{6})$/i.exec((hex||'').trim());
  if(!m)return null;
  const v=parseInt(m[1],16);
  return (0.299*(v>>16&255)+0.587*(v>>8&255)+0.114*(v&255))/255;
}

// Blank tee in any color with the design printed on the chest.
// Black uses the black mockup; every other color tints the white mockup: a layer in the color, cut to the shirt
// shape with a CSS mask, then the white shirt photo on top with "multiply" so its folds and shadows stay.
export function ColorTee({hex,colorName,image,alt='',className=''}:{hex?:string|null;colorName?:string|null;image?:string|null;alt?:string;className?:string}){
  const b=brightness(hex);
  const black=(colorName||'').trim().toLowerCase()==='black'||(b!==null&&b<0.08)||(!hex&&!colorName);
  const white=!black&&(b===null||b>0.93);
  const tee=black?'black':'white';
  return <span className={'ps-tee sh-tee '+tee+' '+className}>
    {!black&&!white&&<span className="sh-tee-tint" style={{background:hex!}} aria-hidden="true"/>}
    <img className={'ps-tee-img'+(!black&&!white?' sh-tee-shade':'')} src={'/mockups/tee-'+tee+'.png'} alt="" draggable={false}/>
    {image?<img className="ps-tee-design" src={image} alt={alt}/>:<Shirt className="ps-tee-empty" size={26} strokeWidth={1.4} aria-hidden="true"/>}
  </span>;
}

export function Breadcrumb({items}:{items:{label:string;href?:string}[]}){
  return <nav className="sh-crumb" aria-label="Breadcrumb">
    <Link href="/">Home</Link>
    {items.map((x,i)=><span key={i}><span className="sh-crumb-sep" aria-hidden="true">›</span>{x.href?<Link href={x.href}>{x.label}</Link>:<span aria-current="page">{x.label}</span>}</span>)}
  </nav>;
}

// Cart → Checkout → Review & Pay → Order Complete. `active` is the current step (0-3).
const STEPS=['Cart','Checkout','Review & Pay','Order Complete'];
const STEP_LINKS=['/cart','/checkout/shipping',null,null];
export function CheckoutSteps({active}:{active:number}){
  return <ol className="sh-steps" aria-label="Checkout progress">
    {STEPS.map((s,i)=>{
      const done=i<active,current=i===active;
      const body=<><span className="sh-step-dot" aria-hidden="true">{done?<Check size={16} strokeWidth={3}/>:i+1}</span><span className="sh-step-label">{s}</span></>;
      return <li key={s} className={'sh-step'+(done?' done':'')+(current?' current':'')} aria-current={current?'step':undefined}>
        {done&&STEP_LINKS[i]?<Link href={STEP_LINKS[i]!}>{body}</Link>:body}
      </li>;
    })}
  </ol>;
}

// Loading / error block with Retry
export function LoadState({error,retry,label='Loading…'}:{error:string;retry:()=>void;label?:string}){
  return <div className="sh-load">{error?<><p className="error">{error}</p><button type="button" className="ps-btn ps-btn-purple" onClick={retry}>Retry</button></>:<p className="sh-muted" aria-busy="true">{label}</p>}</div>;
}

// Cart quote with the remembered promo code. If the code stops being valid (expired, limit reached, minimum
// no longer met), the quote is loaded without it and the reason is returned as promoError.
export async function quoteWithPromo(token:string,method:string,promo:string,state=''):Promise<{quote:ApiCartQuote;promoError:string}>{
  if(!promo)return {quote:await getCartQuote(token,method,'',state),promoError:''};
  try{return {quote:await getCartQuote(token,method,promo,state),promoError:''}}
  catch(e){if(e instanceof ApiError&&e.status===400)return {quote:await getCartQuote(token,method,'',state),promoError:e.message};throw e}
}

// The promo code applied to this cart (kept in sessionStorage, so cart and checkout share it)
export function usePromo(){
  const [code,setCode]=useState('');
  useEffect(()=>{setCode(savedPromo())},[]);
  return {code,set:(c:string)=>{savePromo(c);setCode(c)}};
}

// Promo code box. Apply checks the code with the server first; an invalid code shows the reason and is not kept.
export function PromoBox({token,method,code,setCode,promoError,promoMessage}:{token:string|null;method:string;code:string;setCode:(c:string)=>void;promoError?:string;promoMessage?:string|null}){
  const [input,setInput]=useState(''),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false);
  async function apply(e:React.FormEvent){
    e.preventDefault();
    const c=input.trim().toUpperCase();
    if(!c){setMsg('Enter a promo code.');return}
    if(!token){setMsg('Your cart is empty.');return}
    setBusy(true);setMsg('');
    try{await getCartQuote(token,method,c);setCode(c);setInput('')}
    catch(err){setMsg(errText(err))}
    finally{setBusy(false)}
  }
  if(code)return <div className="sh-promo applied">
    <p className="sh-promo-code"><Tag size={16} aria-hidden="true"/><b>{code}</b> applied<button type="button" className="sh-link" onClick={()=>{setCode('');setMsg('')}}>Remove</button></p>
    {promoError&&<p className="sh-promo-msg error" role="alert">{promoError}</p>}
    {!promoError&&promoMessage&&<p className="sh-promo-msg" role="status">{promoMessage}</p>}
  </div>;
  return <form className="sh-promo" onSubmit={apply}>
    <label className="sh-promo-field"><Tag size={16} aria-hidden="true"/><input value={input} onChange={e=>{setInput(e.target.value);setMsg('')}} placeholder="Enter promo code" aria-label="Promo code" maxLength={40}/></label>
    <button type="submit" className="sh-promo-apply" disabled={busy}>{busy?'Checking…':'Apply'}</button>
    {msg&&<p className="sh-promo-msg error" role="alert">{msg}</p>}
  </form>;
}
