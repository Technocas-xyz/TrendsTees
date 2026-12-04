'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useRouter,usePathname} from 'next/navigation';
import {ChevronDown,Heart,Menu,Palette,Search,Shirt,ShoppingCart,Tag,Truck,UserRound,X} from 'lucide-react';
import {getInterests,getMe,logoutCustomer,type ApiInterest} from '@/lib/api';
import {useStore} from '@/lib/store';
import {PROMO_CODE,PROMO_TEXT,SHOW_PROMO_BANNER,collectionHref,productTypeHref} from '@/lib/config';
import {useProductTypes} from './useProductTypes';
import {InterestIcon} from './interestIcons';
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

// Menu item with a dropdown. Desktop: opens on hover or click. Mobile (inside the hamburger panel): click toggles a list below it.
// "Nature Collection" -> "Nature"
export function shortName(name:string){return name.replace(/\s+collection$/i,'').trim()||name}


// Colors of the round icons in the category bar (one after another)
const ICON_COLORS=['#F97316','#EC4899','#14B8A6','#EAB308','#8B5CF6','#22C55E','#EF4444','#3B82F6','#F59E0B','#06B6D4'];
const PRODUCT_IMG:Record<string,string>={tshirt:'/products/tshirt.webp',hoodie:'/products/hoodie.webp',sweatshirt:'/products/sweatshirt.webp',tanktop:'/products/tanktop.webp',sweatpants:'/products/sweatpants.webp'};

export function SiteHeader({count,user}:{count:number;user?:StoreUser}){
  const {collections}=useStore();
  const [q,setQ]=useState(''),[menu,setMenu]=useState(false);
  const [interests,setInterests]=useState<ApiInterest[]|null>(null);
  const router=useRouter(),pathname=usePathname();
  useEffect(()=>{setMenu(false)},[pathname]);
  // Interests: the category bar and the Shop menu both use them
  useEffect(()=>{getInterests().then(setInterests).catch(()=>setInterests([]))},[]);
  const close=()=>setMenu(false);
  const panel=useDismiss(menu,close);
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
  const barInterests=(interests||[]).filter(i=>(i.design_count??1)>0).sort((a,b)=>(b.design_count||0)-(a.design_count||0)).slice(0,9);
  // Only product types that have an active product
  const types=useProductTypes();
  return <>
    <TopBar/>
    <header className="ps-header">
      <div className="ps-header-main" ref={panel}>
        <button type="button" className="ps-burger" aria-expanded={menu} aria-controls="ps-nav" onClick={()=>setMenu(m=>!m)}>{menu?<X/>:<Menu/>}<span>Shop</span></button>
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
        {/* "Shop" menu: opens under the header on every screen size */}
        <nav id="ps-nav" className={'ps-shopmenu'+(menu?' open':'')} aria-label="Shop">
          <div className="ps-shopmenu-col">
            <h3>Shop</h3>
            <Link href="/designs" onClick={close}>Shop All Designs</Link>
            <Link href="/designs?sort=newest" onClick={close}>New Arrivals</Link>
            <Link href="/designs?sort=popular" onClick={close}>Bestsellers</Link>
            <Link href="/designs?sale=1" onClick={close} className="orange">Sale</Link>
            <h3>Products</h3>
            {(types||[]).map(t=><Link key={t.slug} href={productTypeHref(t.slug)} onClick={close}>{t.label}</Link>)}
          </div>
          <div className="ps-shopmenu-col wide">
            <h3>Collections</h3>
            <div className="ps-shopmenu-grid">{collectionsMenu===null?<span className="ps-dd-note">Loading…</span>:collectionsMenu.map(([text,href])=><Link key={text} href={href} onClick={close}>{text}</Link>)}</div>
          </div>
        </nav>
      </div>
      {/* Category bar like TeePublic: Shop All Designs + interest icons | See All Products + product icons */}
      <nav className="ps-iconbar" aria-label="Categories and products">
        <div className="ps-iconbar-inner">
          <Link href="/designs" className="ps-iconbar-box">Shop All<br/>Designs</Link>
          {barInterests.map((i,n)=><Link key={i.category_slug} href={'/designs?category='+encodeURIComponent(i.category_slug)} className="ps-iconbar-item">
            <span className="ps-iconbar-icon" style={{background:ICON_COLORS[n%ICON_COLORS.length]}}><InterestIcon slug={i.category_slug} size={18}/></span>{i.category_name}</Link>)}
          <span className="ps-iconbar-sep" aria-hidden="true"/>
          <Link href="/designs?view=all" className="ps-iconbar-box">See All<br/>Products</Link>
          {(types||[]).map(t=><Link key={t.slug} href={productTypeHref(t.slug)} className="ps-iconbar-item">
            <span className="ps-iconbar-pic"><img src={PRODUCT_IMG[t.slug]||PRODUCT_IMG.tshirt} alt="" loading="lazy"/></span>{t.label}</Link>)}
        </div>
      </nav>
    </header>
  </>;
}
