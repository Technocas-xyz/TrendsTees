// Page titles, descriptions, canonical links, social previews and Google structured data (server side).
// SITE_URL is the public address of the shop (NEXT_PUBLIC_SITE_URL, set by deploy/install.sh).
// The server reads the API through API_INTERNAL_URL when set (e.g. http://127.0.0.1:8000 on the VPS), else the public API URL.
import type {Metadata} from 'next';
import {STORE_NAME} from './config';

export const SITE_URL=(process.env.NEXT_PUBLIC_SITE_URL||'http://localhost:3000').replace(/\/$/,'');
const PUBLIC_API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000';
const API=(process.env.API_INTERNAL_URL||PUBLIC_API).replace(/\/$/,'');
export const DEFAULT_DESCRIPTION='Original graphic tees and hoodies, designed in-house by the PrintSteez team and printed just for you. Free US shipping on bigger orders.';

// GET from the API on the server; null when it fails (the page still renders, just with default tags). Cached 5 minutes.
export async function apiGet<T>(path:string):Promise<T|null>{
  try{const r=await fetch(API+path,{next:{revalidate:300}});return r.ok?await r.json() as T:null}catch{return null}
}
// share / Google image: a 1200 px WEBP copy instead of the full print file
const absImage=(p?:string|null)=>p?(p.startsWith('http')?p:p.startsWith('/media/')?PUBLIC_API+'/media-thumb/1200/'+p.slice(7):PUBLIC_API+p):undefined;
const clip=(s:string,n=158)=>s.length>n?s.slice(0,n-1).trimEnd()+'…':s;

const INFO:Record<string,[string,string]>={
  faq:['FAQ','Answers about orders, shipping, sizes, returns and payment at '+STORE_NAME+'.'],
  shipping:['Shipping & Delivery','Shipping prices, delivery times and free US shipping at '+STORE_NAME+'.'],
  returns:['Returns & Exchanges','How returns and exchanges work at '+STORE_NAME+'.'],
  contact:['Contact Us','Questions about an order or a design? Contact the '+STORE_NAME+' team.'],
  about:['About '+STORE_NAME,'One in-house design team making original graphic tees, printed to order.'],
  privacy:['Privacy Policy','How '+STORE_NAME+' collects and uses your information.'],
  terms:['Terms of Service','The terms for using '+STORE_NAME+' and buying from us.'],
  cookies:['Cookie Policy','What '+STORE_NAME+' stores in your browser and your cookie choices.'],
  dmca:['Copyright & DMCA','How to report a copyright or trademark concern to '+STORE_NAME+'.'],
  accessibility:['Accessibility','Our accessibility commitment and how to get help.'],
  find:['Browse A–Z','Every interest, niche, collection and tag at '+STORE_NAME+'.'],
};
const PRIVATE=['/cart','/wishlist','/track-order','/checkout/shipping','/checkout/payment','/checkout/confirmation'];

type DesignApi={public_design_code:string;title:string;description:string|null;preview_url:string|null;category_name:string|null;category_slug?:string|null;
  rating_avg?:string|number|null;rating_count?:number;products?:{starting_price:string|number|null}[]};

function page(title:string,description:string,path:string,image?:string,noindex=false):Metadata{
  return {
    title:title+' | '+STORE_NAME, description:clip(description),
    alternates:{canonical:SITE_URL+path},
    openGraph:{title, description:clip(description), url:SITE_URL+path, siteName:STORE_NAME, type:'website', ...(image?{images:[{url:image}]}:{})},
    twitter:{card:image?'summary_large_image':'summary', title, description:clip(description), ...(image?{images:[image]}:{})},
    ...(noindex?{robots:{index:false,follow:true}}:{}),
  };
}

export async function metadataFor(parts:string[],q:Record<string,string|undefined>):Promise<Metadata>{
  const path='/'+parts.join('/');
  if(path==='/')return {...page('Graphic Tees With Real Style',DEFAULT_DESCRIPTION,'/'),title:STORE_NAME+' | Graphic Tees With Real Style'};
  if(PRIVATE.includes(path))return {title:STORE_NAME,robots:{index:false,follow:false}};
  if(parts[0]==='designs'&&parts[1]){
    const d=await apiGet<DesignApi>('/designs/'+encodeURIComponent(parts[1]));
    if(!d)return {title:'Design | '+STORE_NAME};
    return page(d.title+' Graphic Tee',d.description||`${d.title}: an original ${d.category_name?d.category_name.toLowerCase()+' ':''}graphic tee designed in-house by the ${STORE_NAME} team.`,'/designs/'+d.public_design_code,absImage(d.preview_url));
  }
  if(parts[0]==='collections'&&parts[1]){
    const list=await apiGet<{slug:string;name:string;description:string|null;banner_url:string|null}[]>('/collections');
    const c=list?.find(x=>x.slug===parts[1]);
    return c?page(c.name,c.description||c.name+' graphic tees by '+STORE_NAME+'.',path,absImage(c.banner_url)):{title:'Collection not found | '+STORE_NAME,robots:{index:false}};
  }
  if(parts[0]==='tag'&&parts[1]){const t=decodeURIComponent(parts[1]);return page('#'+t+' T-Shirts',`Original graphic tees tagged "${t}", designed in-house by ${STORE_NAME}.`,path)}
  if(path==='/designs'){
    if(q.search)return page('Search: '+q.search,`Graphic tees matching "${q.search}" at ${STORE_NAME}.`,'/designs',undefined,true);
    if(q.category){
      const i=await apiGet<{interest:{category_name:string;description:string|null;banner_url?:string|null}}>('/interests/'+encodeURIComponent(q.category)+'/niches');
      if(i)return page(i.interest.category_name+' T-Shirts',i.interest.description||`Original ${i.interest.category_name.toLowerCase()} graphic tees designed in-house.`,'/designs?category='+encodeURIComponent(q.category),absImage(i.interest.banner_url));
    }
    if(q.sort==='newest')return page('New Arrivals','The newest graphic tees from the '+STORE_NAME+' design team.','/designs?sort=newest');
    if(q.sort==='popular')return page('Bestsellers','Our most popular graphic tees.','/designs?sort=popular');
    return page('All Graphic Tees','Browse every original graphic tee and hoodie at '+STORE_NAME+'.','/designs');
  }
  const info=INFO[parts[0]];
  if(parts.length===1&&info)return page(info[0],info[1],path);
  return {};
}

// Google rich results for a design page: Product (price, availability, rating) + breadcrumb
export async function designJsonLd(code:string){
  const d=await apiGet<DesignApi>('/designs/'+encodeURIComponent(code));
  if(!d)return null;
  const prices=(d.products||[]).map(p=>Number(p.starting_price)).filter(n=>n>0);
  const url=SITE_URL+'/designs/'+d.public_design_code;
  const product:Record<string,unknown>={'@context':'https://schema.org','@type':'Product',name:d.title,description:d.description||d.title+' graphic tee',
    image:absImage(d.preview_url),url,brand:{'@type':'Brand',name:STORE_NAME},sku:d.public_design_code,
    ...(prices.length?{offers:{'@type':'AggregateOffer',priceCurrency:'USD',lowPrice:Math.min(...prices).toFixed(2),highPrice:Math.max(...prices).toFixed(2),availability:'https://schema.org/InStock',url}}:{}),
    ...(d.rating_count&&Number(d.rating_avg)>0?{aggregateRating:{'@type':'AggregateRating',ratingValue:Number(d.rating_avg),reviewCount:d.rating_count}}:{})};
  const crumbs=[{name:'Home',url:SITE_URL+'/'},...(d.category_slug&&d.category_name?[{name:d.category_name,url:SITE_URL+'/designs?category='+d.category_slug}]:[]),{name:d.title,url}];
  const breadcrumb={'@context':'https://schema.org','@type':'BreadcrumbList',itemListElement:crumbs.map((c,i)=>({'@type':'ListItem',position:i+1,name:c.name,item:c.url}))};
  return [product,breadcrumb];
}
