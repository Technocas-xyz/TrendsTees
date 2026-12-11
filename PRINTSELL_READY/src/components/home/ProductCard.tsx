import Link from 'next/link';
import {Heart} from 'lucide-react';
import type {Design} from '@/components/data';
import {ColorTee} from '@/components/shop/ShopBits';

// Reviews do not exist yet. Pass `rating` only when real review data is available; without it the stars row
// stays empty (its height is kept, so all cards in a row stay the same height).
export type Rating={average:number;count:number};

const money=(n:number)=>'$'+n.toFixed(2);
const STAR='M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z';
const MAX_DOTS=5;

function Stars({rating}:{rating:Rating}){
  const filled=Math.round(Math.min(5,Math.max(0,rating.average)));
  return <div className="ps-stars" role="img" aria-label={rating.average.toFixed(1)+' out of 5 stars, '+rating.count+' reviews'}>
    {[1,2,3,4,5].map(i=><svg key={i} width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><path d={STAR} fill={i<=filled?'#F59E0B':'#E5E7EB'}/></svg>)}
    <span>({rating.count.toLocaleString()})</span>
  </div>;
}

type Tee={name:string;hex:string|null};
const BLACK:Tee={name:'Black',hex:'#000000'},WHITE:Tee={name:'White',hex:'#FFFFFF'};

// "#rrggbb" -> [r,g,b] 0..1, or null
function rgb(hex?:string|null){
  const n=parseInt((hex||'').replace('#',''),16);
  return hex&&!Number.isNaN(n)?[(n>>16&255)/255,(n>>8&255)/255,(n&255)/255]:null;
}
// How well a shirt color makes the artwork stand out: difference in brightness + difference in color
function standOut(shirt:number[],art:number[]){
  const light=(c:number[])=>0.299*c[0]+0.587*c[1]+0.114*c[2];
  return Math.abs(light(shirt)-light(art))*1.5+Math.hypot(shirt[0]-art[0],shirt[1]-art[1],shirt[2]-art[2]);
}
// Same number for the same design, so a design keeps its card color between visits
function hashOf(text:string){let h=0;for(const ch of text)h=(h*31+ch.charCodeAt(0))|0;return Math.abs(h)}

// Which shirt color the card shows, and which one it fades to on hover (like TeePublic, cards use many colors)
// - the design's colors (already only the ones that suit the artwork) are ranked by how much the artwork stands out
// - one of the best 6 is picked per design, so neighbouring cards get different colors
// - without color data: black or white (white artwork on black, black artwork on white)
function pickTees(design:Design,index:number):{main:Tee;alt:Tee|null}{
  // measured artwork colors: one of the 3 colors the artwork looks best on (same one every visit, so
  // neighbouring cards are not all the same color), and the next good one on hover
  const best=(design.bestSwatches||[]).filter(s=>rgb(s.hex)).slice(0,3);
  if(design.palette&&best.length>1){const i=hashOf(design.id)%best.length;return {main:best[i],alt:best[(i+1)%best.length]}}
  const art=rgb(design.artColor);
  const options=(design.swatches||[]).filter(s=>rgb(s.hex));
  if(art&&options.length>1){
    const ranked=[...options].sort((x,y)=>standOut(rgb(y.hex)!,art)-standOut(rgb(x.hex)!,art)).slice(0,6);
    const i=hashOf(design.id)%ranked.length;
    return {main:ranked[i],alt:ranked[(i+1)%ranked.length]};
  }
  if(options.length===1)return {main:options[0],alt:null};
  const byIndex=design.tone==='light'&&!design.darkImage?BLACK:design.tone==='dark'?WHITE:index%2===1?WHITE:BLACK;
  return {main:byIndex,alt:null};
}

// Blank tee (or another product) in the chosen color with the design printed in the middle of the chest
// layer: 'main' fades out and 'alt' (the second color) fades in on hover; the alt copy is hidden from screen readers
// product: another product type (hoodie, tank_top, ...) shows the design on that product's mockup instead
function TeeMockup({tee,design,layer,product}:{tee:Tee;design:Design;layer?:'main'|'alt';product?:string}){
  return <span aria-hidden={layer==='alt'||undefined} style={{display:'contents'}}>
    <ColorTee product={product} hex={tee.hex} colorName={tee.name} image={design.image} darkImage={design.darkImage} scale={design.scale} offset={design.offset} alt={layer==='alt'?'':design.name+' on a '+tee.name+' shirt'} className={layer||''}/>
  </span>;
}

// Small dots for the colors the design is available in (at most 5, then "+N")
function ColorDots({swatches}:{swatches:{name:string;hex:string|null}[]}){
  // empty row keeps the card the same height as its neighbours
  if(swatches.length===0)return <div className="ps-dots" aria-hidden="true"/>;
  const shown=swatches.slice(0,MAX_DOTS),more=swatches.length-shown.length;
  return <div className="ps-dots" role="img" aria-label={'Available in '+swatches.length+(swatches.length===1?' color: ':' colors: ')+swatches.map(s=>s.name).join(', ')}>
    {shown.map(s=><span key={s.name} className="ps-dot" title={s.name} style={{background:s.hex||'#D1D5DB'}}/>)}
    {more>0&&<span className="ps-dots-more" aria-hidden="true">+{more}</span>}
  </div>;
}

// product: API product type the card shows (listing filtered by product type); the link opens the design on that product
export function ProductCard({design,index=0,rating,badge,wished,onWish,product}:{design:Design;index?:number;rating?:Rating|null;badge?:'New'|'Bestseller';wished:boolean;onWish:(id:string)=>void;product?:string}){
  const {main,alt}=pickTees(design,index);
  // the design page opens on the same product and shirt color as the card
  const q=new URLSearchParams();
  if(product&&product!=='tshirt')q.set('product',product);
  q.set('color',main.name);
  const href='/designs/'+encodeURIComponent(design.id)+'?'+q.toString();
  // Approved reviews from GET /designs (rating_avg / rating_count), unless a rating is passed in
  if(rating===undefined&&design.reviews>0)rating={average:design.rating,count:design.reviews};
  return <article className={'ps-card'+(alt?' has-alt':'')}>
    <div className="ps-card-pic">
      <Link href={href} className="ps-card-link" aria-label={design.name} tabIndex={-1}>
        <TeeMockup tee={main} design={design} layer={alt?'main':undefined} product={product}/>
        {alt&&<TeeMockup tee={alt} design={design} layer="alt" product={product}/>}
      </Link>
      {badge&&<span className={'ps-badge '+(badge==='New'?'new':'best')}>{badge}</span>}
      <button type="button" className="ps-heart" aria-pressed={wished} aria-label={(wished?'Remove from wishlist: ':'Add to wishlist: ')+design.name} onClick={()=>onWish(design.id)}>
        <Heart size={15} strokeWidth={2.2} fill={wished?'#e11d48':'none'} color={wished?'#e11d48':'#111827'}/>
      </button>
    </div>
    <div className="ps-card-info">
      <Link href={href} className="ps-card-title" title={design.name}>{design.name}</Link>
      <div className="ps-stars-row">{rating&&rating.count>0&&<Stars rating={rating}/>}</div>
      {design.price>0&&<p className="ps-card-price">From {money(design.price)}</p>}
      <ColorDots swatches={design.swatches||[]}/>
    </div>
  </article>;
}

export function ProductCardSkeleton(){
  return <div className="ps-card ps-skel" aria-hidden="true">
    <div className="ps-card-pic"/>
    <div className="ps-card-info"><span className="ps-skel-line"/><span className="ps-skel-line short"/></div>
  </div>;
}
