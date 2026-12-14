'use client';
import {useEffect,useMemo,useRef,useState} from 'react';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {SlidersHorizontal} from 'lucide-react';
import {ApiError,getDesignFacets,getDesignPage,getNiches,imageUrl,toDesign} from '@/lib/api';
import {ProductCard,ProductCardSkeleton} from '@/components/home/ProductCard';
import {Newsletter,SectionError} from '@/components/home/HomeSections';
import {useApi} from '@/components/home/useApi';
import Link from 'next/link';
import {type Collection} from '@/lib/config';
import {shortName} from '@/components/home/SiteHeader';
import {useStore} from '@/lib/store';
import {CategoryHero,type CategoryImage} from './CategoryHero';
import {Filters,type FilterHandlers} from './Filters';
import {NichePills} from './NichePills';
import {Pagination} from './Pagination';
import {RecentlyViewed} from './RecentlyViewed';
import {PER_PAGE,SORTS,activeFilterCount,apiFilters,readQuery,sameText,titleCase} from './query';

function useIsMobile(){
  const [mobile,setMobile]=useState(false);
  useEffect(()=>{
    const mq=window.matchMedia('(max-width: 899px)');
    const update=()=>setMobile(mq.matches);
    update();mq.addEventListener('change',update);
    return()=>mq.removeEventListener('change',update);
  },[]);
  return mobile;
}

// Word used in titles for each product type (?product_type=...)
const NOUNS:Record<string,string>={tshirt:'T-Shirts',hoodie:'Hoodies',longsleeve:'Long Sleeves',sweatshirt:'Sweatshirts',tanktop:'Tank Tops',sweatpants:'Sweatpants',};

// /designs listing, and /collections/<slug> (same page, filtered by the collection from admin > Collections).
// categoryImages = banner images in public/categories (read on the server).
// tag: /tag/<tag> page (designs with that tag)
export function ListingPage({categoryImages,collection=null,tag=null,onWish,wishlist}:{categoryImages:CategoryImage[];collection?:Collection|null;tag?:string|null;onWish:(id:string)=>void;wishlist:string[]}){
  const params=useSearchParams(),router=useRouter(),pathname=usePathname();
  const {freeLabel:FREE_SHIPPING_LABEL}=useStore();
  const query=useMemo(()=>readQuery(params),[params]);
  const mobile=useIsMobile();
  const [filtersOpen,setFiltersOpen]=useState(false);
  const results=useRef<HTMLDivElement>(null),filtersBtn=useRef<HTMLButtonElement>(null);
  useEffect(()=>{if(!mobile)setFiltersOpen(false)},[mobile]);

  // URL for the current listing with some params changed ('' removes one). Any change except the page goes back to page 1.
  function hrefWith(changes:Record<string,string>){
    const p=new URLSearchParams(params.toString());
    for(const [k,v] of Object.entries(changes)){if(v)p.set(k,v);else p.delete(k)}
    if(!('page' in changes))p.delete('page');
    const s=p.toString();
    return pathname+(s?'?'+s:'');
  }
  // push = one back-button step per choice; the price slider uses replace so dragging does not fill the history
  const go=(changes:Record<string,string>,replace=false)=>replace?router.replace(hrefWith(changes),{scroll:false}):router.push(hrefWith(changes),{scroll:false});
  const toResults=()=>results.current?.scrollIntoView({behavior:'smooth',block:'start'});

  const filters=apiFilters(query,collection,tag);
  // with a search and no sort chosen, the best title matches come first
  const pageParams={...filters,sort:query.sort||(query.search?'relevance':undefined),limit:PER_PAGE,offset:(query.page-1)*PER_PAGE};

  // Interest name, description, cover and niches. An unknown slug (or a niche slug used as category) is not an error.
  const info=useApi(async()=>{
    if(!query.category)return null;
    try{return await getNiches(query.category)}
    catch(e){if(e instanceof ApiError&&e.status===404)return null;throw e}
  },'niches|'+query.category);
  const facets=useApi(()=>getDesignFacets(filters),'facets|'+JSON.stringify(filters),true);
  const list=useApi(async()=>{const r=await getDesignPage(pageParams);return {items:r.items.map(toDesign),total:r.total}},'designs|'+JSON.stringify(pageParams),true);

  const interest=info.data?.interest??null;
  const niches=info.data?.niches??[];
  const typeNoun=NOUNS[query.product];
  const noun=typeNoun||'T-Shirts';
  const interestName=interest?.category_name||(query.category?titleCase(query.category):'');
  // one or more picked in the Category filter (?niche=nature,science): "Nature & Science"
  const nameOf=(slug:string)=>niches.find(n=>sameText(n.category_slug,slug))?.category_name||facets.data?.niches.find(n=>sameText(n.category_slug,slug))?.category_name
    ||facets.data?.interests?.find(n=>sameText(n.category_slug,slug))?.category_name||titleCase(slug);
  const nicheName=query.niche?query.niche.split(',').filter(Boolean).map(nameOf).join(' & '):'';
  // Menu pages get their own banner: Sale (/designs?sale=1), New Arrivals (?sort=newest), Bestsellers (?sort=popular)
  const plain=!query.category&&!query.search&&!collection&&!tag;
  const deals=query.sale&&plain;
  const page=deals?'sale':plain&&query.sort==='newest'?'new':plain&&query.sort==='popular'?'best':'';
  const what2=typeNoun||'Tees';
  const PAGE_TEXT:Record<string,[string,string,string]>={
    sale:['SALE','Sale','Graphic '+what2.toLowerCase()+' at a reduced price, for a limited time. Free US shipping on orders over '+FREE_SHIPPING_LABEL+'.'],
    new:['JUST DROPPED','New Arrivals','The newest graphic '+what2.toLowerCase()+', fresh from the PrintSteez studio.'],
    best:['BESTSELLERS','Bestsellers','Our most-ordered graphic '+what2.toLowerCase()+': the designs customers love most.'],
  };
  const pageText=PAGE_TEXT[page];

  const heroTitle=query.search?'Search: "'+query.search+'"':pageText?pageText[1]+(typeNoun?': '+typeNoun:''):interestName?interestName+' '+noun:'All Graphic '+what2;
  const heroText=query.search
    ?'Original graphic tees matching "'+query.search+'"'+(interestName?' in '+interestName:'')+', designed in-house and printed just for you.'
    :pageText?pageText[2]
    :interest?.description||(typeNoun?'Original graphic '+typeNoun.toLowerCase()+', designed in-house by the PrintSteez team and printed just for you.':'Original graphic tees, designed in-house by the PrintSteez team and printed just for you.');
  // The banner image is only a background (the text is code), so it fits any title: search, hoodies, ...
  // no interest chosen: the product's banner (product-hoodie.webp, product-tshirt.webp; all tees = T-Shirts banner)
  const ptype=(query.product||'').toLowerCase().replace(/s$/,'').replace('t-shirt','tshirt');
  const slug=(query.category||(ptype&&ptype!=='tshirt'?'product-'+ptype:'product-tshirt')).toLowerCase();
  // banner uploaded in admin first, then public/categories/<slug>.webp
  const heroImage=pageText?null:interest?.banner_url&&!query.niche?{slug,src:imageUrl(interest.banner_url)!,width:2400,height:533}:categoryImages.find(c=>c.slug===slug)||null;
  const heroCover=heroImage?null:imageUrl(interest?.cover_url);

  const total=list.data?.total??null;
  const pages=total?Math.ceil(total/PER_PAGE):0;
  const what=nicheName||interestName;
  const heading=total===null?'':tag
    ?total.toLocaleString()+(total===1?' design':' designs')+' tagged "'+tag+'"'
    :collection
    ?total.toLocaleString()+(total===1?' design':' designs')+' in '+shortName(collection.name)
    :query.search&&!what
    ?total.toLocaleString()+(total===1?' result':' results')+' for "'+query.search+'"'
    :total.toLocaleString()+' '+(what?what+' '+noun:'Graphic '+(typeNoun||'Tees'));

  const handlers:FilterHandlers={
    onNiche:slug=>go({niche:slug}),
    onPrice:(lo,hi)=>go({price_min:lo,price_max:hi},true),
    onSizes:sizes=>go({sizes:sizes.join(',')}),
    onColors:colors=>go({colors:colors.join(',')}),
    onClear:()=>go({niche:'',price_min:'',price_max:'',sizes:'',colors:''}),
  };
  const closeFilters=()=>{setFiltersOpen(false);filtersBtn.current?.focus()};
  const active=activeFilterCount(query);

  return <main className="pl-listing">
    <div className="pl-wrap">
      {/* banner sits in the same centered container as the filters and grid */}
      {tag?<CategoryHero label="TAG" title={'#'+tag} description={'Original graphic tees tagged "'+tag+'", designed in-house by the PrintSteez team.'} image={null} cover={null}/>:collection?<CategoryHero label="COLLECTION" title={shortName(collection.name)} description={collection.description} image={categoryImages.find(c=>c.slug===collection.slug)||null} plain cover={null}/>:
        <CategoryHero label={pageText?pageText[0]:'GRAPHIC '+what2.toUpperCase()} title={heroTitle} description={heroText} image={heroImage} plain={!query.search&&!!heroImage&&!heroImage.src.startsWith('http')&&heroImage.src.startsWith('/categories/')} cover={heroCover} loading={!!query.category&&!query.search&&info.loading&&!info.data}/>}

      {interest&&!collection&&<NichePills interestName={interest.category_name} interestSlug={interest.category_slug} interestCover={interest.cover_url} niches={niches} active={query.niche} href={n=>hrefWith({niche:n})}/>}

      <div className="pl-layout">
        <Filters facets={facets.data} error={facets.error} retry={facets.retry} query={query} mobile={mobile} open={filtersOpen} onClose={closeFilters} total={total} handlers={handlers}/>

        <div className="pl-results" ref={results}>
          <div className="pl-results-head">
            <h2 aria-live="polite">{heading||<span className="ps-skel-line pl-skel-title" aria-hidden="true"/>}</h2>
            <div className="pl-tools">
              <button type="button" ref={filtersBtn} className="pl-filters-btn" aria-expanded={filtersOpen} aria-controls="pl-filters" onClick={()=>setFiltersOpen(true)}>
                <SlidersHorizontal aria-hidden="true"/>Filters{active>0&&<span className="pl-count">{active}</span>}
              </button>
              <label className="pl-sort">Sort by:
                <select value={query.sort} onChange={e=>go({sort:e.target.value})}>{SORTS.map(([label,value])=><option key={label} value={value}>{label}</option>)}</select>
              </label>
            </div>
          </div>

          {list.error?<SectionError error={list.error} retry={list.retry}/>:!list.data?
            <div className="pl-grid" aria-busy="true">{Array.from({length:8},(_,i)=><ProductCardSkeleton key={i}/>)}</div>:
            list.data.items.length===0?
            <div className="pl-empty">
              {query.page>1&&total?<>
                <h3>This page is empty</h3><p>There are fewer pages now.</p>
                <button type="button" className="ps-btn ps-btn-purple" onClick={()=>go({page:''})}>Go to page 1</button>
              </>:active>0?<>
                <h3>No designs match these filters</h3><p>Try removing a filter.</p>
                <button type="button" className="ps-btn ps-btn-purple" onClick={handlers.onClear}>Clear All Filters</button>
              </>:<>
                {/* nothing here at all (new collection, empty interest, search without results) */}
                <h3>{collection?'This collection is getting its first designs':query.search?'No designs found for "'+query.search+'"':deals?'No sale running right now':'No designs here yet'}</h3>
                <p>{collection?'Our in-house team is working on new pieces for it. Check back soon.':'Try another search, or browse everything we have.'}</p>
                <Link className="ps-btn ps-btn-purple" href="/designs">Browse all designs</Link>
              </>}
            </div>:
            <div className={'pl-grid'+(list.loading?' updating':'')} aria-busy={list.loading}>
              {list.data.items.map((d,i)=><ProductCard key={d.id} design={d} index={i} product={filters.productType||undefined} wished={wishlist.includes(d.id)} onWish={onWish}/>)}
            </div>}

          {list.data&&!list.error&&<Pagination page={query.page} pages={pages} href={n=>hrefWith({page:n>1?String(n):''})} onNavigate={toResults}/>}
        </div>
      </div>

      <RecentlyViewed/>
    </div>
    <Newsletter/>
  </main>;
}
