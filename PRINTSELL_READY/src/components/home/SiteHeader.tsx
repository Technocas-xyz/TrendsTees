'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useRouter,usePathname} from 'next/navigation';
import {ArrowLeft,ArrowRight,ChevronDown,Heart,Menu,Palette,Search,Shirt,ShoppingCart,Tag,Truck,UserRound,X} from 'lucide-react';
import {getDeals,getInterests,getMe,logoutCustomer,type ApiDeals,type ApiInterest} from '@/lib/api';
import {useStore} from '@/lib/store';
import {PROMO_CODE,PROMO_TEXT,SHOW_PROMO_BANNER,collectionHref,productTypeHref} from '@/lib/config';
import {useProductTypes} from './useProductTypes';
import {StickerIcon} from './stickerIcons';
import {Logo} from './Logo';

export type StoreUser={name:string;email:string}|null;

// Closes a popup on outside click or Escape
function useDismiss(open:boolean,close:()=>void){
  const box=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if(!open)return;
    const onDown=(e:MouseEvent)=>{if(box.current&&!box.current.contains(e.target as Node))close()};
    const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')close()};
    document.addEventListener('mousedown',onDown);document.addEventListener('keydown',onKey);
    return()=>{document.removeEventListener('mousedown',onDown);document.removeEventListener('keydown',onKey)};
  },[open]);
  return box;
}

// Account area: "Account / Sign In / Join" when logged out, "Account / Hi, <first name>" with a dropdown when logged in.
// `initial` lets a page that already knows the user skip the GET /auth/me request.
function AccountMenu({initial}:{initial?:StoreUser}){
  const router=useRouter(),pathname=usePathname();
  const [user,setUser]=useState<StoreUser|undefined>(initial),[open,setOpen]=useState(false);
  const box=useDismiss(open,()=>setOpen(false));
  useEffect(()=>{
    if(initial!==undefined)return;
    let live=true;
    getMe().then(u=>{if(live)setUser(u?{name:u.full_name,email:u.email}:null)}).catch(()=>{if(live)setUser(null)});
    return()=>{live=false};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);
  async function signOut(){setOpen(false);await logoutCustomer().catch(()=>{});setUser(null);router.push('/');router.refresh()}
  if(user===undefined)return <span className="ps-action ps-action-placeholder" aria-hidden="true"/>;
  if(!user)return <Link className="ps-action" aria-label="Account: sign in or join" href={pathname&&pathname!=='/'?'/login?next='+encodeURIComponent(pathname):'/login'}>
    <UserRound/><span className="ps-action-text"><b>Account</b><small>Sign In / Join</small></span>
  </Link>;
  return <div className="ps-acct-wrap" ref={box}>
    <button type="button" className="ps-action ps-acct-trigger" aria-haspopup="menu" aria-expanded={open} onClick={()=>setOpen(o=>!o)}>
      <UserRound/><span className="ps-action-text"><b>Account</b><small>Hi, {user.name.trim().split(/\s+/)[0]}</small></span><ChevronDown className="ps-acct-chevron"/>
    </button>
    {open&&<div className="ps-acct-menu" role="menu">
      <Link role="menuitem" href="/account" onClick={()=>setOpen(false)}>Dashboard</Link>
      <Link role="menuitem" href="/account/orders" onClick={()=>setOpen(false)}>My Orders</Link>
      <Link role="menuitem" href="/wishlist" onClick={()=>setOpen(false)}>Wishlist</Link>
      <div className="ps-acct-divider" role="separator"/>
      <button type="button" role="menuitem" className="ps-acct-signout" onClick={signOut}>Sign out</button>
    </div>}
  </div>;
}

function TopBar(){
  // Admin > Settings: an announcement replaces the default trust messages
  const {freeLabel,announcement}=useStore();
  if(announcement)return <div className="ps-topbar"><div className="ps-topbar-inner"><span className="ps-topbar-item"><span className="ps-topbar-icon" aria-hidden="true"><Tag/></span>{announcement}</span></div></div>;
  const items:[React.ReactNode,React.ReactNode][]=[
    [<Truck key="t"/>,<>Free Shipping on Orders {freeLabel}+</>],
    [<Palette key="p"/>,'Designed In-House'],
    [<Shirt key="s"/>,'Unique Graphic Tees'],
  ];
  if(SHOW_PROMO_BANNER)items.push([<Tag key="g"/>,<>Use Code <b className="ps-promo-code">{PROMO_CODE}</b> {PROMO_TEXT}</>]);
  return <div className="ps-topbar"><div className="ps-topbar-inner">
    {items.map(([icon,text],i)=><span key={i} className="ps-topbar-item">{i>0&&<span className="ps-topbar-sep" aria-hidden="true">|</span>}<span className="ps-topbar-icon" aria-hidden="true">{icon}</span>{text}</span>)}
  </div></div>;
}

// Deals bar under the header: bulk / bundle discounts and promo codes the admin marked "show on website".
// Shoppers see the deals before checkout; a code can be copied with one click.
const money=(v:string|number)=>{const n=Number(v);return '$'+(Number.isInteger(n)?n:n.toFixed(2))};
const off=(type:string,v:string|number)=>type==='percent'?Number(v)+'% off':money(v)+' off';
const TYPE_NAME:Record<string,string>={tshirt:'Tee',hoodie:'Hoodie',sweatshirt:'Sweatshirt',tank_top:'Tank',long_sleeve:'Long Sleeve',sweatpants:'Sweatpants'};
function DealsBar(){
  const [deals,setDeals]=useState<ApiDeals|null>(null),[copied,setCopied]=useState('');
  useEffect(()=>{getDeals().then(setDeals).catch(()=>setDeals(null))},[]);
  if(!deals)return null;
  const items:React.ReactNode[]=[];
  for(const r of deals.rules){
    if(r.rule_type==='bulk'&&r.min_total_quantity)items.push(<>Buy <b>{r.min_total_quantity}+ items</b>, get <b>{off(r.discount_type,r.discount_value)}</b></>);
    else if(r.rule_type==='bundle'&&r.product_types?.length)items.push(<><b>{r.product_types.map(t=>TYPE_NAME[t]||t).join(' + ')}</b> bundle: <b>{off(r.discount_type,r.discount_value)}</b></>);
  }
  for(const p of deals.promos){
    const copy=()=>{navigator.clipboard?.writeText(p.code).then(()=>{setCopied(p.code);setTimeout(()=>setCopied(''),1500)}).catch(()=>{})};
    items.push(<>Code <button type="button" className="ps-deal-code" onClick={copy} title="Copy code">{copied===p.code?'Copied!':p.code}</button> <b>{off(p.discount_type,p.discount_value)}</b>{Number(p.min_subtotal)>0&&<> on {money(p.min_subtotal)}+</>}</>);
  }
  if(!items.length)return null;
  return <div className="ps-deals" role="region" aria-label="Current deals"><div className="ps-deals-inner">
    <span className="ps-deals-title"><Tag aria-hidden="true"/>Deals</span>
    {items.map((x,i)=><span key={i} className="ps-deal">{x}</span>)}
    <span className="ps-deals-note">Applied automatically at checkout · codes: enter at checkout</span>
  </div></div>;
}

// Menu item with a dropdown. Desktop: opens on hover or click. Mobile (inside the hamburger panel): click toggles a list below it.
// "Nature Collection" -> "Nature"
export function shortName(name:string){return name.replace(/\s+collection$/i,'').trim()||name}


export function SiteHeader({count,user}:{count:number;user?:StoreUser}){
  const {collections}=useStore();
  const [q,setQ]=useState(''),[menu,setMenu]=useState(false);
  const [interests,setInterests]=useState<ApiInterest[]|null>(null);
  const router=useRouter(),pathname=usePathname();
  useEffect(()=>{setMenu(false)},[pathname]);
  // Interests: the category bar and the Shop menu both use them
  useEffect(()=>{getInterests().then(setInterests).catch(()=>setInterests([]))},[]);
  const close=()=>setMenu(false);
  // Collections in the Shop menu: the collections from admin plus every interest, A to Z, each name once
  // ("Anime Collection" and the Anime interest are the same entry; the word "Collection" is left out)
  const collectionsMenu:[string,string][]|null=interests&&(()=>{
    const seen=new Map<string,[string,string]>();
    const add=(name:string,href:string)=>{const label=shortName(name),key=label.toLowerCase();if(!seen.has(key))seen.set(key,[label,href])};
    collections.forEach(c=>add(c.name,collectionHref(c)));
    interests.forEach(i=>add(i.category_name,'/designs?category='+encodeURIComponent(i.category_slug)));
    return [...seen.values()].sort((a,b)=>a[0].localeCompare(b[0]));
  })();
  // Category bar: the interests with the most designs (like TeePublic's Christmas, Music, Movies, ...)
  // Category bar: a fixed, short list (in this order) of interests that have designs; long names are left out
  // (they are still in the Shop menu). Others fill the gaps if some of these are missing.
  const BAR=['funny','animals','anime','gaming','music','movies','food','vintage','astrology','self-care','sports','fantasy'];
  const withDesigns=(interests||[]).filter(i=>(i.design_count??1)>0&&i.category_name.length<=12);
  const barInterests=[...BAR.map(slug=>withDesigns.find(i=>i.category_slug===slug)).filter((i):i is ApiInterest=>!!i),
    ...withDesigns.filter(i=>!BAR.includes(i.category_slug)).sort((a,b)=>(b.design_count||0)-(a.design_count||0))].slice(0,9);
  // Only product types that have an active product
  const types=useProductTypes();
  return <>
    <TopBar/>
    <header className="ps-header">
      <div className="ps-header-main">
        <button type="button" className="ps-burger" aria-expanded={menu} aria-controls="ps-drawer" onClick={()=>setMenu(true)}><Menu/><span>Shop</span></button>
        <Logo/>
        <form className="ps-search" role="search" onSubmit={e=>{e.preventDefault();close();router.push('/designs?search='+encodeURIComponent(q))}}>
          <input aria-label="Search designs" placeholder="Search graphic tees, designs..." value={q} onChange={e=>setQ(e.target.value)}/>
          <button aria-label="Search"><Search size={19}/></button>
        </form>
        <div className="ps-actions">
          <AccountMenu initial={user}/>
          <Link className="ps-action" aria-label="Wishlist" href="/wishlist"><Heart/><span className="ps-action-text"><b>Wishlist</b></span></Link>
          <Link className="ps-action ps-cart" href="/cart" aria-label={'Cart, '+count+(count===1?' item':' items')}>
            <span className="ps-cart-icon"><ShoppingCart/><span className="ps-cart-count" aria-hidden="true">{count}</span></span>
            <b className="ps-cart-label">Cart</b>
          </Link>
        </div>
      </div>
      {/* Category bar: Shop All Designs + interest stickers | See All Products + product stickers */}
      <nav className="ps-iconbar" aria-label="Categories and products">
        <div className="ps-iconbar-inner">
          <Link href="/designs" className="ps-iconbar-box">Shop All<br/>Designs</Link>
          {barInterests.map(i=><Link key={i.category_slug} href={'/designs?category='+encodeURIComponent(i.category_slug)} className="ps-iconbar-item">
            <StickerIcon slug={i.category_slug} size={30}/>{i.category_name}</Link>)}
          <span className="ps-iconbar-sep" aria-hidden="true"/>
          <Link href="/designs?view=all" className="ps-iconbar-box">See All<br/>Products</Link>
          {(types||[]).map(t=><Link key={t.slug} href={productTypeHref(t.slug)} className="ps-iconbar-item">
            <StickerIcon slug={t.slug} size={30}/>{t.label}</Link>)}
        </div>
      </nav>
    </header>
    <DealsBar/>
    <ShopDrawer open={menu} onClose={close} interests={interests} collectionsMenu={collectionsMenu} types={types}/>
  </>;
}

// ---- "☰ Shop" drawer: slides in from the left over a dimmed page ----
// Main view: big links (Shop Designs, Collections, Apparel), quick links, Popular Products tiles,
// and a "Shop All Designs" button at the bottom. The arrow links open a list inside the drawer.
type View='main'|'designs'|'collections'|'apparel';
function ShopDrawer({open,onClose,interests,collectionsMenu,types}:{open:boolean;onClose:()=>void;interests:ApiInterest[]|null;collectionsMenu:[string,string][]|null;types:{slug:string;label:string}[]|null}){
  const [view,setView]=useState<View>('main');
  useEffect(()=>{if(!open)setView('main')},[open]);
  // Escape closes; the page does not scroll behind the open drawer
  useEffect(()=>{
    if(!open)return;
    const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};
    document.addEventListener('keydown',onKey);
    const old=document.body.style.overflow;document.body.style.overflow='hidden';
    return()=>{document.removeEventListener('keydown',onKey);document.body.style.overflow=old};
  },[open,onClose]);
  const big=(v:View,title:string,sub:string)=><button type="button" className="ps-drawer-big" onClick={()=>setView(v)}>
    <span><b>{title}</b><small>{sub}</small></span><ArrowRight aria-hidden="true"/></button>;
  const lists:Record<Exclude<View,'main'>,{title:string;items:{label:string;href:string;slug:string}[]|null}>={
    designs:{title:'Shop Designs',items:interests&&interests.map(i=>({label:i.category_name,href:'/designs?category='+encodeURIComponent(i.category_slug),slug:i.category_slug}))},
    collections:{title:'Collections',items:collectionsMenu&&collectionsMenu.map(([label,href])=>({label,href,slug:label.toLowerCase().replace(/[^a-z]+/g,'-')}))},
    apparel:{title:'Apparel',items:types&&types.map(t=>({label:t.label,href:productTypeHref(t.slug),slug:t.slug}))},
  };
  return <div className={'ps-drawer-wrap'+(open?' open':'')} aria-hidden={!open}>
    <div className="ps-drawer-dim" onClick={onClose}/>
    <aside id="ps-drawer" className="ps-drawer" role="dialog" aria-modal="true" aria-label="Shop menu">
      <div className="ps-drawer-top">
        {view==='main'?<Logo/>:<button type="button" className="ps-drawer-back" onClick={()=>setView('main')}><ArrowLeft aria-hidden="true"/>Back</button>}
        <button type="button" className="ps-drawer-x" aria-label="Close menu" onClick={onClose}><X/></button>
      </div>
      <div className="ps-drawer-body">
        {view==='main'?<>
          {big('designs','Shop Designs','Every category, from Funny to Fantasy')}
          {big('collections','Collections','Themed drops picked by our team')}
          {big('apparel','Apparel','Tees, hoodies, tank tops and more')}
          <div className="ps-drawer-quick">
            <Link href="/designs?sort=newest" onClick={onClose}>New Arrivals</Link>
            <Link href="/designs?sort=popular" onClick={onClose}>Bestsellers</Link>
            <Link href="/designs?sale=1" onClick={onClose} className="orange">Sale</Link>
          </div>
          <h3 className="ps-drawer-h">Popular Products</h3>
          <div className="ps-drawer-tiles">{(types||[]).map(t=><Link key={t.slug} href={productTypeHref(t.slug)} onClick={onClose} className="ps-drawer-tile">
            <span>{t.label}</span><StickerIcon slug={t.slug} size={40}/></Link>)}</div>
        </>:<>
          <h3 className="ps-drawer-title">{lists[view].title}</h3>
          <div className="ps-drawer-list">{lists[view].items===null?<span className="ps-dd-note">Loading…</span>:lists[view].items!.map(it=>
            <Link key={it.href} href={it.href} onClick={onClose}><StickerIcon slug={it.slug} size={28}/>{it.label}</Link>)}</div>
        </>}
      </div>
      <div className="ps-drawer-foot"><Link href="/designs" onClick={onClose} className="ps-drawer-all">Shop All Designs</Link></div>
    </aside>
  </div>;
}
