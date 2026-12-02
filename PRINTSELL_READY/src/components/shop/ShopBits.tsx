'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {Check,Shirt,Tag} from 'lucide-react';
import {ApiError,getCartQuote,savePromo,savedPromo,type ApiCartQuote} from '@/lib/api';
import {MOCKUP_AREAS,MOCKUP_COLORS,REAL_MOCKUPS} from '@/lib/config';

export const money=(n:number|string)=>'$'+Number(n).toFixed(2);
export const errText=(e:unknown)=>e instanceof Error?e.message:String(e);

// Relative brightness 0..1 of "#rrggbb" (null when not a hex color)
function brightness(hex:string|null|undefined){
  const m=/^#?([0-9a-f]{6})$/i.exec((hex||'').trim());
  if(!m)return null;
  const v=parseInt(m[1],16);
  return (0.299*(v>>16&255)+0.587*(v>>8&255)+0.114*(v&255))/255;
}

// Where the design sits on the mockup: the product's print area (config.ts) + the design's own placement
// (scale 50-120% of the print width, vertical offset in % of the mockup height).
export function mockStyle(product:string|undefined,scale?:number|null,offset?:number|null):React.CSSProperties{
  const a=MOCKUP_AREAS[product||'tshirt']||MOCKUP_AREAS.tshirt;
  const width=a.width*(scale??80)/100;
  // the artwork box is square: its height is width x 648/780 of the photo height, so half of it is width x 0.415
  return {top:(a.center-width*0.415+(offset??0))+'%',width:width+'%'};
}
const slug=(s?:string|null)=>(s||'').trim().toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
// Blank tee or hoodie in any color with the design printed on it.
// A real photo is used when public/mockups/<file>-<color>.webp is listed in REAL_MOCKUPS (config.ts). Every other color
// tints the white photo: a layer in the color, cut to the shirt shape with a CSS mask, then the white photo on top
// with "multiply" so its folds and shadows stay. On dark colors the "dark shirt version" of the artwork is used.
export function ColorTee({hex,colorName,image,darkImage,product='tshirt',scale,offset,alt='',className=''}:{hex?:string|null;colorName?:string|null;image?:string|null;darkImage?:string|null;product?:string;scale?:number|null;offset?:number|null;alt?:string;className?:string}){
  const area=MOCKUP_AREAS[product]||MOCKUP_AREAS.tshirt;
  const color=hex||MOCKUP_COLORS.find(c=>c.name.toLowerCase()===(colorName||'').trim().toLowerCase())?.hex||null;
  const b=brightness(color);
  const black=slug(colorName)==='black'||(b!==null&&b<0.08)||(!color&&!colorName);
  const white=!black&&(b===null||b>0.93);
  const name=area.file+'-'+(black?'black':white?'white':slug(colorName));
  const real=REAL_MOCKUPS.includes(name);
  const tinted=!real&&!white;
  const art=(b!==null?b<0.45:black)&&darkImage?darkImage:image;
  const baseUrl='/mockups/'+(real?name:area.file+'-white')+'.webp';
  const cls=real&&black?'black':'white';
  return <span className={'ps-tee sh-tee '+cls+' '+className} style={{'--cx':area.cx+'%'} as React.CSSProperties}>
    {tinted&&<span className="sh-tee-tint" style={{background:black?'#171717':color||'#D1D5DB',WebkitMaskImage:'url('+baseUrl+')',maskImage:'url('+baseUrl+')'}} aria-hidden="true"/>}
    <img className={'ps-tee-img'+(tinted?' sh-tee-shade':'')} src={baseUrl} alt="" draggable={false}/>
    {/* dark colors: the photo's folds and shadows lightly brightened on top, so a black shirt is not flat */}
    {tinted&&(b===null?black:b<0.35)&&<img className="ps-tee-img sh-tee-folds" src={'/mockups/'+area.file+'-shade.webp'} alt="" aria-hidden="true" draggable={false}/>}
    {art?<img className="ps-tee-design" style={mockStyle(product,scale,offset)} src={art} alt={alt}/>:<Shirt className="ps-tee-empty" size={26} strokeWidth={1.4} aria-hidden="true"/>}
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
