'use client';
import Link from 'next/link';
import {ArrowRight} from 'lucide-react';
import {getInterests} from '@/lib/api';
import {collectionHref} from '@/lib/config';
import {useStore} from '@/lib/store';
import {DesignRow} from '@/components/home/HomeSections';
import {useApi} from '@/components/home/useApi';
import {InterestIcon} from '@/components/home/interestIcons';
import {shortName} from '@/components/home/SiteHeader';
import {CategoryHero} from './CategoryHero';

// Shop All (/designs with nothing chosen), like TeePublic's T-Shirts page:
// Best Sellers (only designs with orders; hidden until there are some) and New Arrivals, then one row of 4 designs per collection and interest with "See All",
// then all categories as icons. The full grid with filters is at /designs?view=all.
const COLORS=['#F97316','#EC4899','#14B8A6','#EAB308','#8B5CF6','#22C55E','#EF4444','#3B82F6','#F59E0B','#06B6D4'];
const dot=(slug:string,n:number)=><span className="ps-row-icon" style={{background:COLORS[n%COLORS.length]}}><InterestIcon slug={slug} size={16}/></span>;

export function ShopAllPage({onWish,wishlist}:{onWish:(id:string)=>void;wishlist:string[]}){
  const {collections}=useStore();
  const interests=useApi(getInterests,'interests');
  // One row per name: collections first (admin order), then interests with designs (most designs first)
  const rows:{key:string;title:string;slug:string;href:string;params:{collection?:string;category?:string}}[]=[];
  const seen=new Set<string>();
  const add=(r:typeof rows[number])=>{const k=r.title.toLowerCase();if(!seen.has(k)){seen.add(k);rows.push(r)}};
  collections.forEach(c=>add({key:'c-'+c.slug,title:shortName(c.name),slug:c.slug,href:collectionHref(c),params:{collection:c.slug}}));
  [...(interests.data||[])].filter(i=>(i.design_count??1)>0).sort((a,b)=>(b.design_count||0)-(a.design_count||0))
    .forEach(i=>add({key:'i-'+i.category_slug,title:i.category_name,slug:i.category_slug,href:'/designs?category='+encodeURIComponent(i.category_slug),params:{category:i.category_slug}}));
  const wish={onWish,wishlist};
  return <main className="ps-home ps-shopall">
    <div className="ps-wrap">
      <CategoryHero label="SHOP ALL" title="Graphic Tees" description="Every original PrintSteez design, on tees, hoodies, tank tops and more. Pick a collection or browse them all." image={null} cover={null}/>
      <DesignRow id="sa-best" title="Best Sellers" subtitle="" href="/designs?sort=popular" linkText="See All" icon={dot('trending',0)} four hideWhenEmpty params={{sort:'popular',minOrders:1,limit:4}} {...wish}/>
      <DesignRow id="sa-new" title="New Arrivals" subtitle="" href="/designs?sort=newest" linkText="See All" icon={dot('new',1)} four params={{sort:'newest',limit:4}} {...wish}/>
      {rows.map((r,n)=><DesignRow key={r.key} id={'sa-'+r.key} title={r.title} subtitle="" href={r.href} linkText="See All" icon={dot(r.slug,n+2)} four hideWhenEmpty params={{...r.params,limit:4}} {...wish}/>)}
      {interests.data&&interests.data.length>0&&<section className="ps-section" aria-labelledby="sa-more">
        <div className="ps-head"><div><h2 id="sa-more">More Categories</h2></div></div>
        <div className="ps-morecats">{interests.data.map((i,n)=><Link key={i.category_slug} href={'/designs?category='+encodeURIComponent(i.category_slug)} className="ps-morecat">
          <span className="ps-morecat-icon" style={{background:COLORS[n%COLORS.length]}}><InterestIcon slug={i.category_slug} size={26}/></span>{i.category_name}</Link>)}</div>
      </section>}
      <div className="ps-shopall-end"><Link href="/designs?view=all" className="ps-btn ps-btn-purple">Browse every design <ArrowRight size={16}/></Link></div>
    </div>
  </main>;
}
