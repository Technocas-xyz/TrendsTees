'use client';
// Store-wide settings and collections from the API (admin > Settings and admin > Collections), shared by every page.
// Until the API answers (or when it is down) the values from config.ts are used, so the site always renders.
import {createContext,useContext,useEffect,useState} from 'react';
import {getCollections,getSettings,type ApiSettings} from './api';
import {COLLECTIONS,DELIVERY_BUSINESS_DAYS,FREE_SHIPPING_THRESHOLD,SOCIAL_LINKS,type Collection} from './config';

export type Store = {
  freeShipping:number; freeLabel:string;          // free standard shipping at or above this subtotal
  deliveryDays:{min:number;max:number};           // "Estimated delivery" on the design page
  announcement:string;                            // top bar text ('' = default trust messages)
  supportEmail:string; supportPhone:string;
  social:Record<string,string>;
  collections:Collection[]; collectionsLoaded:boolean;
  findCollection:(slug:string)=>Collection|null;
  // admin > Content (empty = the built-in version)
  sizeChart:Record<string,{size:string;chest:number;length:number}[]>;
  hero:{image_url:string;alt:string;link:string}|null;
  aboutText:string;
  faq:{q:string;a:string}[];
};

const money=(n:number)=>'$'+(Number.isInteger(n)?String(n):n.toFixed(2));

function build(settings:ApiSettings|null, collections:Collection[]|null):Store{
  const free=typeof settings?.free_shipping_threshold==='number'?settings.free_shipping_threshold:FREE_SHIPPING_THRESHOLD;
  const list=collections||COLLECTIONS;
  return {
    freeShipping:free, freeLabel:money(free),
    deliveryDays:settings?.delivery_business_days||DELIVERY_BUSINESS_DAYS,
    announcement:settings?.announcement_text||'',
    supportEmail:settings?.support_email||'', supportPhone:settings?.support_phone||'',
    social:{...SOCIAL_LINKS,...(settings?.social_links||{})},
    collections:list, collectionsLoaded:collections!==null,
    findCollection:slug=>list.find(c=>c.slug===slug.toLowerCase())||null,
    sizeChart:settings?.size_chart||{},
    hero:settings?.hero_banner?.image_url?{image_url:settings.hero_banner.image_url,alt:settings.hero_banner.alt||'',link:settings.hero_banner.link||'/designs'}:null,
    aboutText:settings?.about_text||'',
    faq:settings?.faq_items||[],
  };
}

const StoreContext=createContext<Store>(build(null,null));
export const useStore=()=>useContext(StoreContext);

export function StoreProvider({children}:{children:React.ReactNode}){
  const [settings,setSettings]=useState<ApiSettings|null>(null);
  const [collections,setCollections]=useState<Collection[]|null>(null);
  useEffect(()=>{
    let live=true;
    getSettings().then(s=>{if(live)setSettings(s)}).catch(()=>{});
    getCollections().then(list=>{if(live)setCollections(list.map(c=>({slug:c.slug,name:c.name,alt:c.alt,description:c.description||'',banner_url:c.banner_url,show_on_home:c.show_on_home})))})
      .catch(()=>{if(live)setCollections(COLLECTIONS)});
    return()=>{live=false};
  },[]);
  return <StoreContext.Provider value={build(settings,collections)}>{children}</StoreContext.Provider>;
}
