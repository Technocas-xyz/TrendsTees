'use client';
// Admin > Catalog (interests & niches, collections, Editor's Picks), Products & Stock, Customers, Store Settings,
// Reports (CSV) and Bulk Import. Every call goes to admin_catalog.py, which checks the permission and writes the audit log.
import {useState} from 'react';
import Link from 'next/link';
import {Plus,Pencil,X,Upload,Trash2,Download,Star,Save,Search} from 'lucide-react';
import {
  imageUrl,getDesignPage,
  getCatalogCategories,createCategory,updateCategory,uploadCategoryImage,removeCategoryImage,
  getAdminCollections,createCollection,updateCollection,uploadCollectionBanner,getCollectionPicks,addCollectionPicks,removeCollectionPick,
  getFeaturedDesigns,setFeatured,
  getAdminProducts,updateProduct,setProductPricing,addProductColor,updateVariant,setVariantStock,clearVariantStock,
  getCustomers,getCustomer,setCustomerStatus,reportCsvUrl,
  getStoreSettings,saveStoreSettings,importDesigns,uploadHeroImage,thumbUrl,
  type ApiMe,type ApiCatalogCategory,type ApiCategoryBody,type ApiAdminCollection,type ApiCollectionBody,type ApiPickedDesign,
  type ApiAdminProduct,type ApiAdminVariant,type ApiCustomer,type ApiCustomerDetail,type ApiImportRow,
} from '@/lib/api';
import {useLoad,LoadState,StatusPill,RowMenu,AdminPager,errMsg,sessionEnded,can,label} from './AdminPanels';

const money=(n:string|number)=>'$'+Number(n).toFixed(2);
const day=(s:string|null)=>s?new Date(s).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):'—';

function Modal({title,onClose,children}:{title:string;onClose:()=>void;children:React.ReactNode}){
  return <div className="adm-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}>
    <div className="adm-modal"><div className="adm-modalhead"><h2>{title}</h2><button onClick={onClose} aria-label="Close"><X size={20}/></button></div>{children}</div>
  </div>;
}

// Runs an admin call, shows its error, and returns the result (or null on error)
function useAction(){
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  async function run<T>(fn:()=>Promise<T>):Promise<T|null>{
    setBusy(true);setError('');
    try{return await fn()}catch(e){if(!sessionEnded(e))setError(errMsg(e));return null}finally{setBusy(false)}
  }
  return {busy,error,setError,run};
}

function Thumb({url,alt}:{url:string|null;alt:string}){
  return url?<img className="adm-thumb" src={imageUrl(url)!} alt={alt}/>:<span className="adm-thumb adm-thumb-empty" aria-hidden="true"/>;
}

// ================================================================ Catalog: interests, niches, collections, picks

export function CatalogPanel({me}:{me:ApiMe}){
  const [tab,setTab]=useState<'interests'|'collections'|'picks'>('interests');
  const manage=can(me,'catalog.manage');
  return <div className="adm-stack">
    <div className="adm-tabs adm-tabs-card">{([['interests','Interests & Niches'],['collections','Collections'],['picks',"Editor's Picks"]] as const).map(([k,l])=><button key={k} className={tab===k?'active':''} onClick={()=>setTab(k)}>{l}</button>)}</div>
    {tab==='interests'?<InterestsTab manage={manage}/>:tab==='collections'?<CollectionsTab manage={manage}/>:<PicksTab manage={manage||can(me,'designs.manage')}/>}
  </div>;
}

function InterestsTab({manage}:{manage:boolean}){
  const tree=useLoad(getCatalogCategories,'categories');
  const [edit,setEdit]=useState<{cat:ApiCatalogCategory|null;parent:number|null}|null>(null);
  const reload=tree.retry;
  return <section className="adm-table-panel">
    <div className="adm-panel-head"><h2>Interests & niches</h2>{manage&&<button className="adm-purple" onClick={()=>setEdit({cat:null,parent:null})}><Plus size={16}/> New interest</button>}</div>
    <p className="adm-muted" style={{marginTop:0}}>Interests are the main themes (your team&apos;s Macro theme); niches sit under them (Micro theme). Trending interests show on the home page. Hidden ones disappear from the store.</p>
    {!tree.data?<LoadState error={tree.error} retry={tree.retry}/>:tree.data.length===0?<div className="adm-empty">No interests yet.</div>:
    <div className="adm-scroll"><table className="adm-table"><thead><tr><th>Name</th><th>Slug</th><th>Designs</th><th>Banner / icon</th><th>Trending</th><th>Order</th><th>Status</th><th></th></tr></thead><tbody>
      {tree.data.flatMap(i=>[i,...(i.niches||[])]).map(c=>{const niche=c.parent_category_id!==null;return <tr key={c.category_id}>
        <td style={{paddingLeft:niche?34:11}}>{niche?'↳ ':''}<b>{c.category_name}</b>{c.description&&<><br/><small className="adm-muted">{c.description.slice(0,70)}</small></>}</td>
        <td>{c.category_slug}</td><td>{c.published_designs}</td>
        <td>{niche?(c.icon_url?<Thumb url={c.icon_url} alt=""/>:'—'):(c.banner_url?<img className="adm-banner-thumb" src={imageUrl(c.banner_url)!} alt=""/>:<small className="adm-muted">default</small>)}</td>
        <td>{niche?'':c.is_trending?<Star size={15} fill="#f59e0b" color="#f59e0b"/>:'—'}</td><td>{c.display_order}</td><td><StatusPill status={c.category_status}/></td>
        <td>{manage&&<div className="adm-rowactions"><button className="adm-light" onClick={()=>setEdit({cat:c,parent:c.parent_category_id})}><Pencil size={14}/> Edit</button>
          {!niche&&<button className="adm-light" onClick={()=>setEdit({cat:null,parent:c.category_id})}><Plus size={14}/> Niche</button>}</div>}</td>
      </tr>})}
    </tbody></table></div>}
    {edit&&<CategoryForm cat={edit.cat} parent={edit.parent} interests={(tree.data||[]).filter(x=>x.parent_category_id===null)} onClose={()=>setEdit(null)} onSaved={()=>{setEdit(null);reload()}}/>}
  </section>;
}

function CategoryForm({cat,parent,interests,onClose,onSaved}:{cat:ApiCatalogCategory|null;parent:number|null;interests:ApiCatalogCategory[];onClose:()=>void;onSaved:()=>void}){
  const [f,setF]=useState({name:cat?.category_name||'',slug:cat?.category_slug||'',description:cat?.description||'',status:cat?.category_status==='hidden'?'hidden':'active',
    is_trending:cat?.is_trending||false,display_order:String(cat?.display_order??1),parent_id:parent===null?'':String(parent)});
  const [current,setCurrent]=useState(cat);
  const a=useAction();
  const niche=f.parent_id!=='';
  async function save(e:React.FormEvent){
    e.preventDefault();
    const body:ApiCategoryBody={name:f.name,slug:f.slug||undefined,description:f.description,status:f.status,is_trending:f.is_trending,display_order:Number(f.display_order)||0,parent_id:niche?Number(f.parent_id):null};
    const r=await a.run(()=>cat?updateCategory(cat.category_id,body):createCategory(body));
    if(r)onSaved();
  }
  async function upload(kind:'banner'|'icon',file:File|undefined){
    if(!file||!current)return;
    const r=await a.run(()=>uploadCategoryImage(current.category_id,kind,file));if(r)setCurrent(r);
  }
  async function remove(kind:'banner'|'icon'){if(!current)return;const r=await a.run(()=>removeCategoryImage(current.category_id,kind));if(r)setCurrent(r)}
  return <Modal title={cat?'Edit '+cat.category_name:niche?'New niche':'New interest'} onClose={onClose}>
    <form className="adm-form" onSubmit={save}>
      <div className="adm-modalgrid">
        <label>Name<input type="text" value={f.name} onChange={e=>setF({...f,name:e.target.value})} maxLength={120} required/></label>
        <label>Slug (URL, empty = from name)<input type="text" value={f.slug} onChange={e=>setF({...f,slug:e.target.value.toLowerCase()})} maxLength={140} placeholder="e.g. pet-lovers"/></label>
        <label>Under interest<select value={f.parent_id} onChange={e=>setF({...f,parent_id:e.target.value})} disabled={!!cat&&!cat.parent_category_id&&!!cat.niches?.length}>
          <option value="">— none (top-level interest) —</option>{interests.filter(i=>i.category_id!==cat?.category_id).map(i=><option key={i.category_id} value={i.category_id}>{i.category_name}</option>)}</select></label>
        <label>Status<select value={f.status} onChange={e=>setF({...f,status:e.target.value})}><option value="active">Active</option><option value="hidden">Hidden</option></select></label>
        <label>Display order<input type="number" min="0" max="999" value={f.display_order} onChange={e=>setF({...f,display_order:e.target.value})}/></label>
        {!niche&&<label className="adm-check"><input type="checkbox" checked={f.is_trending} onChange={e=>setF({...f,is_trending:e.target.checked})}/><span>Trending<small>Shown in "Trending Interests" on the home page</small></span></label>}
      </div>
      <label className="adm-wide-label">Description (banner text)<textarea rows={2} value={f.description} onChange={e=>setF({...f,description:e.target.value})} maxLength={500}/></label>
      {current?<div className="adm-imagerow">
        {!niche&&<div><b>Banner</b><small>2400×533, no text (text is added by the site). Empty = the built-in banner.</small>
          {current.banner_url&&<img className="adm-banner-thumb big" src={imageUrl(current.banner_url)!} alt=""/>}
          <div className="adm-rowactions"><label className="adm-light"><Upload size={14}/> Upload<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>upload('banner',e.target.files?.[0])}/></label>{current.banner_url&&<button type="button" className="adm-light" onClick={()=>remove('banner')}><Trash2 size={14}/> Remove</button>}</div></div>}
        {niche&&<div><b>Icon</b><small>Square image for the niche pill. Empty = its newest design.</small>
          {current.icon_url&&<Thumb url={current.icon_url} alt=""/>}
          <div className="adm-rowactions"><label className="adm-light"><Upload size={14}/> Upload<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>upload('icon',e.target.files?.[0])}/></label>{current.icon_url&&<button type="button" className="adm-light" onClick={()=>remove('icon')}><Trash2 size={14}/> Remove</button>}</div></div>}
      </div>:<p className="adm-muted">Save first, then edit it again to upload a {niche?'icon':'banner'}.</p>}
      {a.error&&<div className="adm-error">{a.error}</div>}
      <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={a.busy}>{a.busy?'Saving…':'Save'}</button></div>
    </form>
  </Modal>;
}

function CollectionsTab({manage}:{manage:boolean}){
  const list=useLoad(getAdminCollections,'collections');
  const [edit,setEdit]=useState<ApiAdminCollection|'new'|null>(null),[picks,setPicks]=useState<ApiAdminCollection|null>(null);
  return <section className="adm-table-panel">
    <div className="adm-panel-head"><h2>Collections</h2>{manage&&<button className="adm-purple" onClick={()=>setEdit('new')}><Plus size={16}/> New collection</button>}</div>
    <p className="adm-muted" style={{marginTop:0}}>A collection holds designs whose title or tags contain one of its words, and/or all designs of one interest, plus any designs you pick by hand. Each one has its own page at /collections/&lt;slug&gt;.</p>
    {!list.data?<LoadState error={list.error} retry={list.retry}/>:list.data.length===0?<div className="adm-empty">No collections yet.</div>:
    <div className="adm-scroll"><table className="adm-table"><thead><tr><th>Banner</th><th>Name</th><th>Matches</th><th>Picked</th><th>Designs</th><th>Home</th><th>Status</th><th></th></tr></thead><tbody>
      {list.data.map(c=><tr key={c.collection_id}>
        <td>{c.banner_url?<img className="adm-banner-thumb" src={imageUrl(c.banner_url)!} alt=""/>:<small className="adm-muted">{['nature','anime','retro'].includes(c.collection_slug)?'built-in':'text tile'}</small>}</td>
        <td><b>{c.collection_name}</b><br/><Link className="adm-muted" href={'/collections/'+c.collection_slug} target="_blank">/collections/{c.collection_slug}</Link></td>
        <td>{[c.match_terms.length?'words: '+c.match_terms.join(', '):'',c.category_slug?'interest: '+c.category_slug:''].filter(Boolean).join(' · ')||'hand-picked only'}</td>
        <td>{c.picked_designs}</td><td>{c.published_designs??'—'}</td><td>{c.show_on_home?'Yes':'No'}</td><td><StatusPill status={c.collection_status}/></td>
        <td>{manage&&<div className="adm-rowactions"><button className="adm-light" onClick={()=>setEdit(c)}><Pencil size={14}/> Edit</button><button className="adm-light" onClick={()=>setPicks(c)}>Designs</button></div>}</td>
      </tr>)}
    </tbody></table></div>}
    {edit&&<CollectionForm col={edit==='new'?null:edit} onClose={()=>setEdit(null)} onSaved={()=>{setEdit(null);list.retry()}}/>}
    {picks&&<PicksModal col={picks} onClose={()=>{setPicks(null);list.retry()}}/>}
  </section>;
}

function CollectionForm({col,onClose,onSaved}:{col:ApiAdminCollection|null;onClose:()=>void;onSaved:()=>void}){
  const [f,setF]=useState({name:col?.collection_name||'',slug:col?.collection_slug||'',description:col?.description||'',banner_alt:col?.banner_alt||'',
    terms:(col?.match_terms||[]).join(', '),category_slug:col?.category_slug||'',status:col?.collection_status||'active',show_on_home:col?.show_on_home??true,display_order:String(col?.display_order??1)});
  const [current,setCurrent]=useState(col);
  const interests=useLoad(getCatalogCategories,'categories-for-collection');
  const a=useAction();
  async function save(e:React.FormEvent){
    e.preventDefault();
    const body:ApiCollectionBody={name:f.name,slug:f.slug||undefined,description:f.description,banner_alt:f.banner_alt,match_terms:f.terms.split(',').map(x=>x.trim()).filter(Boolean),
      category_slug:f.category_slug||null,status:f.status,show_on_home:f.show_on_home,display_order:Number(f.display_order)||0};
    const r=await a.run(()=>col?updateCollection(col.collection_id,body):createCollection(body));
    if(r)onSaved();
  }
  async function upload(file:File|undefined){if(!file||!current)return;const r=await a.run(()=>uploadCollectionBanner(current.collection_id,file));if(r)setCurrent(r)}
  return <Modal title={col?'Edit '+col.collection_name:'New collection'} onClose={onClose}>
    <form className="adm-form" onSubmit={save}>
      <div className="adm-modalgrid">
        <label>Name<input type="text" value={f.name} onChange={e=>setF({...f,name:e.target.value})} maxLength={120} required/></label>
        <label>Slug (URL, empty = from name)<input type="text" value={f.slug} onChange={e=>setF({...f,slug:e.target.value.toLowerCase()})} maxLength={140}/></label>
        <label>Words (comma separated, max 10)<input type="text" value={f.terms} onChange={e=>setF({...f,terms:e.target.value})} placeholder="beach, summer, surf"/></label>
        <label>Interest (optional)<select value={f.category_slug} onChange={e=>setF({...f,category_slug:e.target.value})}><option value="">— any —</option>{(interests.data||[]).map(i=><option key={i.category_id} value={i.category_slug}>{i.category_name}</option>)}</select></label>
        <label>Status<select value={f.status} onChange={e=>setF({...f,status:e.target.value})}><option value="active">Active</option><option value="draft">Draft</option><option value="hidden">Hidden</option></select></label>
        <label>Display order<input type="number" min="0" max="999" value={f.display_order} onChange={e=>setF({...f,display_order:e.target.value})}/></label>
        <label className="adm-check"><input type="checkbox" checked={f.show_on_home} onChange={e=>setF({...f,show_on_home:e.target.checked})}/><span>Show on home page<small>"Curated Collections" and the header menu</small></span></label>
        <label>Banner alt text<input type="text" value={f.banner_alt} onChange={e=>setF({...f,banner_alt:e.target.value})} maxLength={200}/></label>
      </div>
      <label className="adm-wide-label">Description<textarea rows={2} value={f.description} onChange={e=>setF({...f,description:e.target.value})} maxLength={500}/></label>
      {current?<div className="adm-imagerow"><div><b>Banner</b><small>Wide image, the collection title can be drawn in. Empty = a purple text tile.</small>
        {current.banner_url&&<img className="adm-banner-thumb big" src={imageUrl(current.banner_url)!} alt=""/>}
        <label className="adm-light" style={{width:'fit-content'}}><Upload size={14}/> Upload banner<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>upload(e.target.files?.[0])}/></label></div></div>
        :<p className="adm-muted">Save first, then edit it again to upload a banner.</p>}
      {a.error&&<div className="adm-error">{a.error}</div>}
      <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={a.busy}>{a.busy?'Saving…':'Save'}</button></div>
    </form>
  </Modal>;
}

// Search published designs by title and pick them (used by collections and Editor's Picks)
function DesignPicker({onPick,busy}:{onPick:(d:{code:string;title:string})=>void;busy:boolean}){
  const [q,setQ]=useState(''),[results,setResults]=useState<{code:string;title:string;preview:string|null}[]|null>(null);
  async function search(e:React.FormEvent){e.preventDefault();if(!q.trim())return;
    try{const r=await getDesignPage({search:q.trim(),limit:12});setResults(r.items.map(d=>({code:d.public_design_code,title:d.title,preview:d.preview_url})))}catch{setResults([])}}
  return <div>
    <form className="adm-table-tools" onSubmit={search}><div className="adm-search"><Search size={16}/><input placeholder="Search designs by title…" value={q} onChange={e=>setQ(e.target.value)}/></div><button className="adm-light" type="submit">Search</button></form>
    {results&&(results.length===0?<p className="adm-muted">No published designs found.</p>:<div className="adm-pickgrid">{results.map(d=><button type="button" key={d.code} disabled={busy} onClick={()=>onPick({code:d.code,title:d.title})}><Thumb url={d.preview} alt=""/><span>{d.title}</span><Plus size={14}/></button>)}</div>)}
  </div>;
}

function PickedList({items,onRemove}:{items:ApiPickedDesign[];onRemove:(code:string)=>void}){
  if(!items.length)return <div className="adm-empty">Nothing picked yet.</div>;
  return <div className="adm-pickgrid">{items.map(d=><div key={d.public_design_code} className="adm-picked"><Thumb url={d.preview_url} alt=""/><span>{d.title}{d.design_status!=='published'&&<small> ({label(d.design_status)})</small>}</span><button type="button" onClick={()=>onRemove(d.public_design_code)} aria-label={'Remove '+d.title}><X size={14}/></button></div>)}</div>;
}

function PicksModal({col,onClose}:{col:ApiAdminCollection;onClose:()=>void}){
  const picks=useLoad(()=>getCollectionPicks(col.collection_id),'picks|'+col.collection_id);
  const a=useAction();
  return <Modal title={'Designs in '+col.collection_name} onClose={onClose}>
    <p className="adm-muted" style={{marginTop:0}}>Hand-picked designs are always in the collection, on top of the ones matched by its words or interest.</p>
    <DesignPicker busy={a.busy} onPick={async d=>{if(await a.run(()=>addCollectionPicks(col.collection_id,[d.code])))picks.retry()}}/>
    <h3 className="adm-subhead">Picked ({picks.data?.length??0})</h3>
    {!picks.data?<LoadState error={picks.error} retry={picks.retry}/>:<PickedList items={picks.data} onRemove={async code=>{if(await a.run(()=>removeCollectionPick(col.collection_id,code)))picks.retry()}}/>}
    {a.error&&<div className="adm-error">{a.error}</div>}
  </Modal>;
}

function PicksTab({manage}:{manage:boolean}){
  const picks=useLoad(getFeaturedDesigns,'featured');
  const a=useAction();
  return <section className="adm-table-panel">
    <div className="adm-panel-head"><h2>Editor&apos;s Picks</h2></div>
    <p className="adm-muted" style={{marginTop:0}}>Featured designs appear in the &quot;Editor&apos;s Picks&quot; row on the home page (the row is hidden when nothing is picked).</p>
    {manage&&<DesignPicker busy={a.busy} onPick={async d=>{if(await a.run(()=>setFeatured(d.code,true)))picks.retry()}}/>}
    <h3 className="adm-subhead">Featured ({picks.data?.length??0})</h3>
    {!picks.data?<LoadState error={picks.error} retry={picks.retry}/>:<PickedList items={picks.data} onRemove={async code=>{if(manage&&await a.run(()=>setFeatured(code,false)))picks.retry()}}/>}
    {a.error&&<div className="adm-error">{a.error}</div>}
  </section>;
}

// ================================================================ Products, prices and stock

const SIZE_LIST=['XS','S','M','L','XL','2XL','3XL','4XL','5XL'];

export function ProductsPanel({me}:{me:ApiMe}){
  const data=useLoad(getAdminProducts,'products');
  const manage=can(me,'catalog.manage'),stock=can(me,'inventory.manage');
  const [open,setOpen]=useState<number|null>(null),[edit,setEdit]=useState<ApiAdminProduct|null>(null),[pricing,setPricing]=useState<ApiAdminProduct|null>(null),[color,setColor]=useState<ApiAdminProduct|null>(null);
  const replace=(p:ApiAdminProduct)=>data.setData(d=>d&&{...d,products:d.products.map(x=>x.product_id===p.product_id?p:x)});
  if(!data.data)return <LoadState error={data.error} retry={data.retry}/>;
  const threshold=data.data.low_stock_threshold;
  return <div className="adm-stack">
    {data.data.products.map(p=>{
      const prices=p.variants.map(v=>Number(v.customer_price)),colors=Array.from(new Set(p.variants.map(v=>v.color_name||'—')));
      const low=p.variants.filter(v=>v.quantity_on_hand!==null&&(v.quantity_on_hand-(v.quantity_reserved||0))<=threshold).length;
      return <section className="adm-table-panel" key={p.product_id}>
        <div className="adm-panel-head"><div><h2>{p.product_name} <StatusPill status={p.product_status}/></h2>
          <small className="adm-muted">{p.product_code} · {label(p.product_type)} · {p.variants.length} variants · {colors.length} colors · {prices.length?money(Math.min(...prices))+' – '+money(Math.max(...prices)):'no prices'} · printed in {p.production_days_min}–{p.production_days_max} days{low?' · ':''}{low>0&&<b style={{color:'#db3f52'}}>{low} low stock</b>}</small></div>
          <div className="adm-rowactions">{manage&&<><button className="adm-light" onClick={()=>setEdit(p)}><Pencil size={14}/> Details</button><button className="adm-light" onClick={()=>setPricing(p)}>Prices</button><button className="adm-light" onClick={()=>setColor(p)}><Plus size={14}/> Color</button></>}
          <button className="adm-purple" onClick={()=>setOpen(open===p.product_id?null:p.product_id)}>{open===p.product_id?'Hide variants':'Variants & stock'}</button></div></div>
        {open===p.product_id&&<VariantsTable product={p} manage={manage} stock={stock} threshold={threshold} onChange={v=>replace({...p,variants:p.variants.map(x=>x.product_variant_id===v.product_variant_id?v:x)})}/>}
      </section>})}
    {edit&&<ProductForm p={edit} onClose={()=>setEdit(null)} onSaved={p=>{replace(p);setEdit(null)}}/>}
    {pricing&&<PricingForm p={pricing} onClose={()=>setPricing(null)} onSaved={p=>{replace(p);setPricing(null)}}/>}
    {color&&<ColorForm p={color} onClose={()=>setColor(null)} onSaved={p=>{replace(p);setColor(null)}}/>}
    <p className="adm-muted">Stock: a variant without a stock count is print on demand (always available). Once you set a count it is tracked, and the size/color disappears from the store at 0. Low-stock alerts use the threshold in Settings ({threshold}).</p>
  </div>;
}

function VariantsTable({product,manage,stock,threshold,onChange}:{product:ApiAdminProduct;manage:boolean;stock:boolean;threshold:number;onChange:(v:ApiAdminVariant)=>void}){
  const a=useAction();
  const [draft,setDraft]=useState<Record<number,{price:string;qty:string}>>({});
  const val=(v:ApiAdminVariant)=>draft[v.product_variant_id]||{price:String(Number(v.customer_price)),qty:v.quantity_on_hand===null?'':String(v.quantity_on_hand)};
  async function savePrice(v:ApiAdminVariant){const price=Number(val(v).price);if(!(price>=0))return;const r=await a.run(()=>updateVariant(v.product_variant_id,{customer_price:price}));if(r)onChange({...v,customer_price:r.customer_price})}
  async function saveQty(v:ApiAdminVariant){const raw=val(v).qty.trim();
    if(raw===''){if(v.quantity_on_hand!==null&&await a.run(()=>clearVariantStock(v.product_variant_id)))onChange({...v,quantity_on_hand:null,quantity_reserved:null});return}
    const q=Math.floor(Number(raw));if(!(q>=0))return;if(await a.run(()=>setVariantStock(v.product_variant_id,q,v.reorder_level||0)))onChange({...v,quantity_on_hand:q,quantity_reserved:v.quantity_reserved||0})}
  async function toggle(v:ApiAdminVariant){const next=v.variant_status==='active'?'hidden':'active';const r=await a.run(()=>updateVariant(v.product_variant_id,{variant_status:next}));if(r)onChange({...v,variant_status:r.variant_status})}
  const set=(v:ApiAdminVariant,k:'price'|'qty',x:string)=>setDraft(d=>({...d,[v.product_variant_id]:{...val(v),[k]:x}}));
  return <>{a.error&&<div className="adm-error">{a.error}</div>}<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Color</th><th>Size</th><th>SKU</th><th>Price</th><th>In stock (empty = print on demand)</th><th>Reserved</th><th>Status</th><th></th></tr></thead><tbody>
    {product.variants.map(v=>{const avail=v.quantity_on_hand===null?null:v.quantity_on_hand-(v.quantity_reserved||0);return <tr key={v.product_variant_id}>
      <td><span className="adm-swatch" style={{background:v.color_hex||'#ccc'}}/> {v.color_name||'—'}</td><td>{v.size_code||'—'}</td><td><small>{v.sku}</small></td>
      <td>{manage?<span className="adm-inline"><input type="number" min="0" step="0.01" value={val(v).price} onChange={e=>set(v,'price',e.target.value)} onBlur={()=>{if(Number(val(v).price)!==Number(v.customer_price))savePrice(v)}}/></span>:money(v.customer_price)}{v.compare_at_price?<small className="adm-muted"> sale, was {money(v.compare_at_price)}</small>:null}</td>
      <td>{stock?<span className="adm-inline"><input type="number" min="0" step="1" placeholder="POD" value={val(v).qty} onChange={e=>set(v,'qty',e.target.value)} onBlur={()=>{if(val(v).qty!==(v.quantity_on_hand===null?'':String(v.quantity_on_hand)))saveQty(v)}}/>{avail!==null&&avail<=threshold&&<b style={{color:'#db3f52',marginLeft:6}}>low</b>}</span>:(v.quantity_on_hand??'POD')}</td>
      <td>{v.quantity_reserved??'—'}</td><td><StatusPill status={v.variant_status}/></td>
      <td>{manage&&<RowMenu name={v.sku} items={[{label:v.variant_status==='active'?'Hide from store':'Show in store',onClick:()=>toggle(v)}]}/>}</td>
    </tr>})}
  </tbody></table></div><p className="adm-muted">Prices and stock save when you leave the field.</p></>;
}

function ProductForm({p,onClose,onSaved}:{p:ApiAdminProduct;onClose:()=>void;onSaved:(p:ApiAdminProduct)=>void}){
  const [f,setF]=useState({product_name:p.product_name,description:p.description||'',material_details:p.material_details||'',care_instructions:p.care_instructions||'',product_status:p.product_status,production_days_min:String(p.production_days_min),production_days_max:String(p.production_days_max)});
  const a=useAction();
  async function save(e:React.FormEvent){e.preventDefault();const r=await a.run(()=>updateProduct(p.product_id,{...f,description:f.description||null,material_details:f.material_details||null,care_instructions:f.care_instructions||null,production_days_min:Number(f.production_days_min),production_days_max:Number(f.production_days_max)}));if(r)onSaved(r)}
  return <Modal title={'Edit '+p.product_name} onClose={onClose}><form className="adm-form" onSubmit={save}>
    <div className="adm-modalgrid">
      <label>Name<input type="text" value={f.product_name} onChange={e=>setF({...f,product_name:e.target.value})} required maxLength={150}/></label>
      <label>Status<select value={f.product_status} onChange={e=>setF({...f,product_status:e.target.value})}><option value="active">Active (sold)</option><option value="draft">Draft</option><option value="hidden">Hidden</option><option value="archived">Archived</option></select></label>
      <label>Printing days (min)<input type="number" min="0" max="60" value={f.production_days_min} onChange={e=>setF({...f,production_days_min:e.target.value})}/></label>
      <label>Printing days (max)<input type="number" min="0" max="60" value={f.production_days_max} onChange={e=>setF({...f,production_days_max:e.target.value})}/></label>
    </div>
    <label className="adm-wide-label">Description<textarea rows={3} value={f.description} onChange={e=>setF({...f,description:e.target.value})} maxLength={2000}/></label>
    <label className="adm-wide-label">Material (e.g. 100% cotton, 180 gsm)<textarea rows={2} value={f.material_details} onChange={e=>setF({...f,material_details:e.target.value})} maxLength={1000}/></label>
    <label className="adm-wide-label">Care instructions<textarea rows={2} value={f.care_instructions} onChange={e=>setF({...f,care_instructions:e.target.value})} maxLength={1000}/></label>
    {a.error&&<div className="adm-error">{a.error}</div>}
    <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={a.busy}>{a.busy?'Saving…':'Save'}</button></div>
  </form></Modal>;
}

function PricingForm({p,onClose,onSaved}:{p:ApiAdminProduct;onClose:()=>void;onSaved:(p:ApiAdminProduct)=>void}){
  const priceOf=(size:string)=>{const v=p.variants.find(x=>x.size_code===size);return v?Number(v.customer_price):null};
  const base=priceOf('M')??priceOf('S')??0;
  const comp=Number(p.variants.find(x=>x.size_code==='M')?.compare_at_price||0);
  const [f,setF]=useState<Record<string,string>>({base:String(base),compare:comp?String(comp):'',...Object.fromEntries(['2XL','3XL','4XL','5XL'].map(s=>[s,String(Math.max(0,(priceOf(s)??base)-base))]))});
  const a=useAction();
  async function save(e:React.FormEvent){e.preventDefault();const r=await a.run(()=>setProductPricing(p.product_id,Number(f.base),{'2XL':Number(f['2XL'])||0,'3XL':Number(f['3XL'])||0,'4XL':Number(f['4XL'])||0,'5XL':Number(f['5XL'])||0},Number(f.compare)>0?Number(f.compare):null));if(r)onSaved(r)}
  return <Modal title={'Prices: '+p.product_name} onClose={onClose}><form className="adm-form" onSubmit={save}>
    <p className="adm-muted" style={{marginTop:0}}>Sets every color and size at once: base price + the extra for 2XL / 3XL / 4XL / 5XL (XS costs the base price). For a sale, enter the regular price: the design page shows it crossed out with &quot;Save %&quot;. You can still change single variants afterwards.</p>
    <div className="adm-modalgrid">
      <label>Base price, XS–XL ($)<input type="number" min="0" step="0.01" value={f.base} onChange={e=>setF({...f,base:e.target.value})} required/></label>
      <label>Sale: regular price, S–XL ($, empty = no sale)<input type="number" min="0" step="0.01" value={f.compare} onChange={e=>setF({...f,compare:e.target.value})} placeholder="e.g. 25.00"/></label>
      <label>Extra for 2XL ($)<input type="number" min="0" step="0.01" value={f['2XL']} onChange={e=>setF({...f,'2XL':e.target.value})}/></label>
      <label>Extra for 3XL ($)<input type="number" min="0" step="0.01" value={f['3XL']} onChange={e=>setF({...f,'3XL':e.target.value})}/></label>
      <label>Extra for 4XL ($)<input type="number" min="0" step="0.01" value={f['4XL']} onChange={e=>setF({...f,'4XL':e.target.value})}/></label>
      <label>Extra for 5XL ($)<input type="number" min="0" step="0.01" value={f['5XL']} onChange={e=>setF({...f,'5XL':e.target.value})}/></label>
    </div>
    {a.error&&<div className="adm-error">{a.error}</div>}
    <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={a.busy}>{a.busy?'Saving…':'Apply to all variants'}</button></div>
  </form></Modal>;
}

function ColorForm({p,onClose,onSaved}:{p:ApiAdminProduct;onClose:()=>void;onSaved:(p:ApiAdminProduct)=>void}){
  const base=Number(p.variants.find(v=>v.size_code==='M')?.customer_price??p.variants[0]?.customer_price??0);
  const [f,setF]=useState({color_name:'',color_hex:'#000000',price:String(base),sizes:[...SIZE_LIST]});
  const a=useAction();
  async function save(e:React.FormEvent){e.preventDefault();const r=await a.run(()=>addProductColor(p.product_id,{color_name:f.color_name,color_hex:f.color_hex,sizes:f.sizes,price:Number(f.price)}));if(r)onSaved(r)}
  return <Modal title={'New color: '+p.product_name} onClose={onClose}><form className="adm-form" onSubmit={save}>
    <div className="adm-modalgrid">
      <label>Color name<input type="text" value={f.color_name} onChange={e=>setF({...f,color_name:e.target.value})} required maxLength={80} placeholder="Forest Green"/></label>
      <label>Color<input type="color" value={f.color_hex} onChange={e=>setF({...f,color_hex:e.target.value})}/></label>
      <label>Price for each size ($)<input type="number" min="0" step="0.01" value={f.price} onChange={e=>setF({...f,price:e.target.value})} required/></label>
    </div>
    <div className="adm-sizepick">{SIZE_LIST.map(s=><label key={s} className="adm-check"><input type="checkbox" checked={f.sizes.includes(s)} onChange={e=>setF({...f,sizes:e.target.checked?[...f.sizes,s]:f.sizes.filter(x=>x!==s)})}/>{s}</label>)}</div>
    <p className="adm-muted">The store shows this color on a tinted white mockup until a real photo is added (public/mockups).</p>
    {a.error&&<div className="adm-error">{a.error}</div>}
    <div className="adm-modalactions"><button type="button" className="adm-light" onClick={onClose}>Cancel</button><button type="submit" className="adm-purple" disabled={a.busy||!f.sizes.length}>{a.busy?'Saving…':'Add color'}</button></div>
  </form></Modal>;
}

// ================================================================ Customers

export function CustomersPanel({me}:{me:ApiMe}){
  const [search,setSearch]=useState(''),[q,setQ]=useState(''),[page,setPage]=useState(1),[open,setOpen]=useState<number|null>(null);
  const per=30;
  const list=useLoad(()=>getCustomers(q,(page-1)*per,per),'customers|'+q+'|'+page);
  return <div className="adm-stack"><section className="adm-table-panel">
    <form className="adm-table-tools" onSubmit={e=>{e.preventDefault();setPage(1);setQ(search.trim())}}>
      <div className="adm-search"><Search size={16}/><input placeholder="Search by name or email…" value={search} onChange={e=>setSearch(e.target.value)}/></div>
      <button className="adm-light" type="submit">Search</button>
      {can(me,'customers.view')&&<a className="adm-light" href={reportCsvUrl('customers')}><Download size={15}/> Export CSV</a>}
    </form>
    {!list.data?<LoadState error={list.error} retry={list.retry}/>:<>
      <div className="adm-resultcount">{list.data.total} customer{list.data.total===1?'':'s'} (staff accounts are under Users & Roles)</div>
      {list.data.items.length===0?<div className="adm-empty">No customers found.</div>:<div className="adm-scroll"><table className="adm-table"><thead><tr><th>Name</th><th>Email</th><th>Orders</th><th>Total spent</th><th>Last order</th><th>Joined</th><th>Status</th><th></th></tr></thead><tbody>
        {list.data.items.map((c:ApiCustomer)=><tr key={c.user_id}><td><b>{c.full_name}</b></td><td>{c.email}</td><td>{c.orders_count}</td><td>{money(c.total_spent)}</td><td>{day(c.last_order_at)}</td><td>{day(c.created_at)}</td><td><StatusPill status={c.account_status}/></td>
          <td><button className="adm-light" onClick={()=>setOpen(c.user_id)}>View</button></td></tr>)}
      </tbody></table></div>}
      <AdminPager page={page} pages={Math.ceil(list.data.total/per)} onPage={setPage}/>
    </>}
  </section>
  {open!==null&&<CustomerModal id={open} manage={can(me,'customers.manage')} onClose={()=>{setOpen(null);list.retry()}}/>}
  </div>;
}

function CustomerModal({id,manage,onClose}:{id:number;manage:boolean;onClose:()=>void}){
  const c=useLoad(()=>getCustomer(id),'customer|'+id);
  const a=useAction();
  async function toggle(d:ApiCustomerDetail){const r=await a.run(()=>setCustomerStatus(id,d.account_status!=='disabled'));if(r)c.setData(x=>x&&{...x,account_status:r.account_status})}
  return <Modal title={c.data?c.data.full_name:'Customer'} onClose={onClose}>
    {!c.data?<LoadState error={c.error} retry={c.retry}/>:<>
      <div className="adm-fieldsview adm-fieldsgrid">
        <div><small>Email</small><strong>{c.data.email}</strong></div><div><small>Status</small><strong><StatusPill status={c.data.account_status}/></strong></div>
        <div><small>Orders</small><strong>{c.data.orders_count}</strong></div><div><small>Total spent</small><strong>{money(c.data.total_spent)}</strong></div>
        <div><small>Joined</small><strong>{day(c.data.created_at)}</strong></div><div><small>Newsletter / marketing</small><strong>{c.data.marketing_allowed?'Yes':'No'}</strong></div>
      </div>
      <h3 className="adm-subhead">Orders</h3>
      {c.data.orders.length===0?<p className="adm-muted">No orders.</p>:<div className="adm-scroll"><table className="adm-table"><tbody>{c.data.orders.map(o=><tr key={o.order_public_code}><td><Link href={'/admin/orders?order='+encodeURIComponent(o.order_public_code)}><b>{o.order_public_code}</b></Link></td><td>{day(o.placed_at)}</td><td><StatusPill status={o.order_status}/></td><td>{money(o.order_total)}</td></tr>)}</tbody></table></div>}
      {c.data.addresses.length>0&&<><h3 className="adm-subhead">Saved addresses</h3>{c.data.addresses.map((x,i)=><p key={i} className="adm-muted">{x.address_label}: {x.recipient_name}, {x.line_1}{x.line_2?', '+x.line_2:''}, {x.city}, {x.state_region} {x.postal_code}, {x.country_code}</p>)}</>}
      {c.data.reviews.length>0&&<><h3 className="adm-subhead">Reviews</h3>{c.data.reviews.map((r,i)=><p key={i} className="adm-muted">{'★'.repeat(r.rating)} {r.design_title}{r.title?' — '+r.title:''} ({label(r.status)})</p>)}</>}
      {a.error&&<div className="adm-error">{a.error}</div>}
      {manage&&c.data.account_status!=='closed'&&<div className="adm-modalactions"><button className={c.data.account_status==='disabled'?'adm-purple':'adm-danger'} disabled={a.busy} onClick={()=>toggle(c.data!)}>{c.data.account_status==='disabled'?'Enable account':'Disable account'}</button></div>}
    </>}
  </Modal>;
}

// ================================================================ Store settings

const SOCIAL_FIELDS=[['instagram','Instagram'],['tiktok','TikTok'],['youtube','YouTube'],['x','X (Twitter)'],['facebook','Facebook']] as const;
type Days={min:number;max:number};

export function StoreSettingsPanel({me}:{me:ApiMe}){
  const rows=useLoad(getStoreSettings,'store-settings');
  if(!rows.data)return <LoadState error={rows.error} retry={rows.retry}/>;
  const values=Object.fromEntries(rows.data.map(r=>[r.key,r.value]));
  return <StoreSettingsForm key={JSON.stringify(values)} initial={values} manage={can(me,'settings.manage')}/>;
}

function StoreSettingsForm({initial,manage}:{initial:Record<string,unknown>;manage:boolean}){
  const days=(k:string):Days=>(initial[k] as Days)||{min:0,max:0};
  const [f,setF]=useState({
    free_shipping_threshold:String(initial.free_shipping_threshold??''),standard_shipping_price:String(initial.standard_shipping_price??''),
    standard_shipping_days:days('standard_shipping_days'),express_shipping_enabled:initial.express_shipping_enabled!==false,
    express_shipping_price:String(initial.express_shipping_price??''),express_shipping_days:days('express_shipping_days'),
    delivery_business_days:days('delivery_business_days'),announcement_text:String(initial.announcement_text??''),
    support_email:String(initial.support_email??''),support_phone:String(initial.support_phone??''),
    low_stock_threshold:String(initial.low_stock_threshold??25),social:{...(initial.social_links as Record<string,string>||{})},
    sales_tax_enabled:initial.sales_tax_enabled===true,
    // percent per state code, kept as text while typing
    sales_tax_rates:Object.fromEntries(Object.entries((initial.sales_tax_rates as Record<string,number>)||{}).map(([k,v])=>[k,String(v)])) as Record<string,string>,
  });
  const a=useAction(),[saved,setSaved]=useState(false);
  const daysInput=(k:'standard_shipping_days'|'express_shipping_days'|'delivery_business_days',which:'min'|'max')=>
    <input type="number" min="0" max="60" value={f[k][which]} disabled={!manage} onChange={e=>setF({...f,[k]:{...f[k],[which]:Number(e.target.value)}})}/>;
  async function save(e:React.FormEvent){
    e.preventDefault();setSaved(false);
    const r=await a.run(()=>saveStoreSettings({
      free_shipping_threshold:Number(f.free_shipping_threshold),standard_shipping_price:Number(f.standard_shipping_price),standard_shipping_days:f.standard_shipping_days,
      express_shipping_enabled:f.express_shipping_enabled,express_shipping_price:Number(f.express_shipping_price),express_shipping_days:f.express_shipping_days,
      delivery_business_days:f.delivery_business_days,announcement_text:f.announcement_text,support_email:f.support_email,support_phone:f.support_phone,
      low_stock_threshold:Math.floor(Number(f.low_stock_threshold)),social_links:f.social,
      sales_tax_enabled:f.sales_tax_enabled,
      sales_tax_rates:Object.fromEntries(Object.entries(f.sales_tax_rates).map(([k,v])=>[k,Number(v)||0])),
    }));
    if(r)setSaved(true);
  }
  return <form className="adm-form adm-stack" onSubmit={save}>
    <section className="adm-panel"><h2>Shipping</h2>
      <div className="adm-formgrid">
        <label>Free standard shipping from ($, 0 = never)<input type="number" min="0" step="0.01" value={f.free_shipping_threshold} disabled={!manage} onChange={e=>setF({...f,free_shipping_threshold:e.target.value})}/></label>
        <label>Standard shipping price ($)<input type="number" min="0" step="0.01" value={f.standard_shipping_price} disabled={!manage} onChange={e=>setF({...f,standard_shipping_price:e.target.value})}/></label>
        <label>Standard: business days (min – max)<span className="adm-pair">{daysInput('standard_shipping_days','min')}–{daysInput('standard_shipping_days','max')}</span></label>
        <label className="adm-check"><input type="checkbox" checked={f.express_shipping_enabled} disabled={!manage} onChange={e=>setF({...f,express_shipping_enabled:e.target.checked})}/><span>Offer Express shipping</span></label>
        <label>Express shipping price ($)<input type="number" min="0" step="0.01" value={f.express_shipping_price} disabled={!manage||!f.express_shipping_enabled} onChange={e=>setF({...f,express_shipping_price:e.target.value})}/></label>
        <label>Express: business days (min – max)<span className="adm-pair">{daysInput('express_shipping_days','min')}–{daysInput('express_shipping_days','max')}</span></label>
        <label>&quot;Estimated delivery&quot; on design pages (business days, printing + standard)<span className="adm-pair">{daysInput('delivery_business_days','min')}–{daysInput('delivery_business_days','max')}</span></label>
        <label>Low stock alert at (units)<input type="number" min="0" step="1" value={f.low_stock_threshold} disabled={!manage} onChange={e=>setF({...f,low_stock_threshold:e.target.value})}/></label>
      </div>
      <p className="adm-muted">Checkout, the cart, the free-shipping bar and the help pages all use these values right away.</p>
    </section>
    <section className="adm-panel"><h2>Sales tax</h2>
      <label className="adm-check"><input type="checkbox" checked={f.sales_tax_enabled} disabled={!manage} onChange={e=>setF({...f,sales_tax_enabled:e.target.checked})}/><span>Charge sales tax at checkout (by the shipping state)</span></label>
      <p className="adm-muted">Percent per state, on the items after discounts (not on shipping). These are the statewide base rates: check them with your accountant. 0 = no tax in that state.</p>
      <div className="adm-taxgrid">{Object.keys(f.sales_tax_rates).sort().map(code=>
        <label key={code}>{code}<input type="number" min="0" max="20" step="0.001" value={f.sales_tax_rates[code]} disabled={!manage||!f.sales_tax_enabled}
          onChange={e=>setF({...f,sales_tax_rates:{...f.sales_tax_rates,[code]:e.target.value}})}/></label>)}</div>
    </section>
    <section className="adm-panel"><h2>Top bar and contact</h2>
      <div className="adm-formgrid">
        <label>Announcement (empty = default messages)<input type="text" maxLength={160} value={f.announcement_text} disabled={!manage} onChange={e=>setF({...f,announcement_text:e.target.value})} placeholder="Holiday sale: 15% off with code HOLIDAY15"/></label>
        <label>Support email<input type="email" maxLength={200} value={f.support_email} disabled={!manage} onChange={e=>setF({...f,support_email:e.target.value})}/></label>
        <label>Support phone (optional)<input type="text" maxLength={40} value={f.support_phone} disabled={!manage} onChange={e=>setF({...f,support_phone:e.target.value})}/></label>
      </div>
    </section>
    <section className="adm-panel"><h2>Social links</h2>
      <div className="adm-formgrid">{SOCIAL_FIELDS.map(([k,l])=><label key={k}>{l}<input type="url" placeholder="https://…" value={f.social[k]||''} disabled={!manage} onChange={e=>setF({...f,social:{...f.social,[k]:e.target.value}})}/></label>)}</div>
      <p className="adm-muted">An icon shows in the footer only when its link is filled in.</p>
    </section>
    {a.error&&<div className="adm-error">{a.error}</div>}
    {saved&&<div className="adm-notice">Settings saved. The store uses them from the next page load.</div>}
    {manage&&<div><button className="adm-purple" type="submit" disabled={a.busy}><Save size={16}/> {a.busy?'Saving…':'Save settings'}</button></div>}
  </form>;
}

// ================================================================ Reports (CSV)

export function ReportsPanel({me}:{me:ApiMe}){
  const reports:{kind:'orders'|'customers'|'designs';title:string;text:string;perm:string}[]=[
    {kind:'orders',title:'Orders',text:'Every order with status, payment, totals, promo code and tracking.',perm:'orders.view'},
    {kind:'customers',title:'Customers',text:'Customer accounts with orders count, total spent and last order.',perm:'customers.view'},
    {kind:'designs',title:'Designs',text:'All designs with interest, status, featured flag and times ordered.',perm:'designs.view'},
  ];
  return <div className="adm-reportgrid">{reports.filter(r=>can(me,r.perm)||can(me,'reports.view')).map(r=><section key={r.kind} className="adm-panel">
    <h2>{r.title}</h2><p className="adm-muted">{r.text}</p><a className="adm-purple" href={reportCsvUrl(r.kind)}><Download size={15}/> Download CSV</a>
  </section>)}</div>;
}

// ================================================================ Bulk import (Excel + images)

export function ImportPanel(){
  const [sheet,setSheet]=useState<File|null>(null),[images,setImages]=useState<File[]>([]);
  const [opts,setOpts]=useState({allowOpaque:false,createCategories:true});
  const [result,setResult]=useState<{ok:boolean;dry_run?:boolean;imported:number;rows:ApiImportRow[]}|null>(null);
  const a=useAction();
  async function run(dryRun:boolean){
    if(!sheet)return;setResult(null);
    const r=await a.run(()=>importDesigns(sheet,images,{dryRun,...opts}));if(r)setResult(r);
  }
  const canImport=!!result&&result.ok&&result.dry_run&&result.rows.some(r=>r.result==='would import');
  return <div className="adm-bodygrid"><section className="adm-panel">
    <h2><Upload size={19}/> Import designs from Excel</h2>
    <div className="adm-formgrid">
      <label>Excel sheet (.xlsx)<input type="file" accept=".xlsx" onChange={e=>{setSheet(e.target.files?.[0]||null);setResult(null)}}/></label>
      <label>Images (select all of them){' '}<input type="file" accept="image/png,image/jpeg,image/webp" multiple onChange={e=>{setImages(Array.from(e.target.files||[]));setResult(null)}}/></label>
      <label className="adm-check"><input type="checkbox" checked={opts.createCategories} onChange={e=>setOpts({...opts,createCategories:e.target.checked})}/><span>Create missing interests / niches<small>From the interest and niche columns</small></span></label>
      <label className="adm-check"><input type="checkbox" checked={opts.allowOpaque} onChange={e=>setOpts({...opts,allowOpaque:e.target.checked})}/><span>Import images with artwork warnings<small>Not PNG, no transparency, under 3000 px or over 15 MB</small></span></label>
    </div>
    <div className="adm-rowactions"><button className="adm-light" disabled={!sheet||a.busy} onClick={()=>run(true)}>{a.busy?'Checking…':'1. Check'}</button><button className="adm-purple" disabled={!canImport||a.busy} onClick={()=>run(false)}>2. Import</button></div>
    {a.error&&<div className="adm-error">{a.error}</div>}
    {result&&<><div className={result.ok?'adm-notice':'adm-error'}>{!result.ok?'Some rows have problems. Nothing was imported: fix the Excel or images and check again.':result.dry_run?`Check OK: ${result.rows.filter(r=>r.result==='would import').length} would be imported, ${result.rows.filter(r=>r.result!=='would import').length} skipped.`:`Done: ${result.imported} design(s) imported.`}</div>
      <div className="adm-scroll"><table className="adm-table"><thead><tr><th>Row</th><th>Result</th><th>Details</th></tr></thead><tbody>{result.rows.map((r,i)=><tr key={i}><td>{r.row}</td><td><StatusPill status={r.result.replace(/ /g,'_')}/></td><td style={{whiteSpace:'normal'}}>{r.detail}</td></tr>)}</tbody></table></div></>}
  </section>
  <aside className="adm-sidepanel"><h3>How it works</h3>
    <p>Columns: <b>image_file, title, description, interest, niche, tags, products, status</b>. image_file is the exact file name of one of the selected images.</p>
    <div className="adm-guide"><b>Rules</b><p>Every row is checked first. If one row has an error, nothing is saved.</p><p>Images already imported are skipped, so running it again is safe.</p><p>products empty = all active products. status = draft or published.</p></div>
    <p className="adm-muted">For very large batches (hundreds of images) the command line script backend/import_designs.py is faster.</p>
  </aside></div>;
}

// ================================================================ Content: home banner, About, FAQ, size guide

type ChartRow={size:string;chest:number;length:number};
const CHART_TYPES:[string,string][]=[['tshirt','T-Shirt'],['hoodie','Hoodie'],['long_sleeve','Long Sleeve'],['sweatshirt','Sweatshirt'],['tank_top','Tank Top'],['sweatpants','Sweatpants']];
// sweatpants are measured at the waist (flat) and the inseam
const chartLabels=(t:string)=>t==='sweatpants'?['Waist, flat (in)','Inseam (in)']:['Chest width (in)','Length (in)'];

export function ContentPanel({me}:{me:ApiMe}){
  const rows=useLoad(getStoreSettings,'content-settings');
  if(!rows.data)return <LoadState error={rows.error} retry={rows.retry}/>;
  const v=Object.fromEntries(rows.data.map(r=>[r.key,r.value]));
  return <ContentForm key={JSON.stringify(v)} initial={v} manage={can(me,'settings.manage')}/>;
}

function ContentForm({initial,manage}:{initial:Record<string,unknown>;manage:boolean}){
  const hero0=(initial.hero_banner||{}) as {image_url?:string;alt?:string;link?:string};
  const [hero,setHero]=useState({image_url:hero0.image_url||'',alt:hero0.alt||'',link:hero0.link||'/designs'});
  const [about,setAbout]=useState(String(initial.about_text||''));
  const [faq,setFaq]=useState<{q:string;a:string}[]>((initial.faq_items as {q:string;a:string}[])||[]);
  const [chart,setChart]=useState<Record<string,ChartRow[]>>((initial.size_chart as Record<string,ChartRow[]>)||{});
  const [type,setType]=useState('tshirt');
  const a=useAction(),[saved,setSaved]=useState(false);
  // sizes each product type comes in (T-Shirt S-5XL, Tank Top XS-5XL, others S-3XL)
  const rangeOf=(t:string)=>t==='tshirt'?SIZE_LIST.slice(1):t==='tank_top'?SIZE_LIST:t==='long_sleeve'?SIZE_LIST.slice(0,7):SIZE_LIST.slice(1,7);
  const rowsFor=(t:string)=>rangeOf(t).map(s=>chart[t]?.find(r=>r.size===s)||{size:s,chest:0,length:0});
  function setCell(size:string,k:'chest'|'length',val:string){
    setChart(c=>({...c,[type]:rowsFor(type).map(r=>r.size===size?{...r,[k]:Number(val)}:r)}));
  }
  async function upload(file:File|undefined){if(!file)return;const r=await a.run(()=>uploadHeroImage(file));if(r)setHero(h=>({...h,image_url:r.image_url}))}
  async function save(e:React.FormEvent){
    e.preventDefault();setSaved(false);
    // only sizes with both numbers filled are kept
    const cleanChart=Object.fromEntries(Object.entries(chart).map(([t,rs])=>[t,rs.filter(r=>r.chest>0&&r.length>0)]).filter(([,rs])=>(rs as ChartRow[]).length>0));
    const r=await a.run(()=>saveStoreSettings({hero_banner:hero.image_url?hero:{},about_text:about,faq_items:faq.filter(f=>f.q.trim()||f.a.trim()),size_chart:cleanChart}));
    if(r)setSaved(true);
  }
  return <form className="adm-form adm-stack" onSubmit={save}>
    <section className="adm-panel"><h2>Home page banner</h2>
      <p className="adm-muted">Upload a wide banner (about 2170×725, text can be drawn in it). The whole banner links to the page below. Remove it to go back to the built-in banner.</p>
      {hero.image_url?<img src={thumbUrl(hero.image_url,1200)!} alt="" className="adm-hero-preview"/>:<div className="adm-empty">Using the built-in banner.</div>}
      {manage&&<div className="adm-rowactions" style={{margin:'10px 0'}}><label className="adm-light" style={{cursor:'pointer'}}><Upload size={14}/> Upload banner<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>upload(e.target.files?.[0])}/></label>
        {hero.image_url&&<button type="button" className="adm-light" onClick={()=>setHero({image_url:'',alt:'',link:'/designs'})}><Trash2 size={14}/> Use built-in banner</button>}</div>}
      {hero.image_url&&<div className="adm-formgrid">
        <label>Description for screen readers / Google<input type="text" maxLength={200} value={hero.alt} disabled={!manage} onChange={e=>setHero({...hero,alt:e.target.value})} placeholder="Holiday sale: 15% off all graphic tees"/></label>
        <label>Link (a page of this site)<input type="text" maxLength={200} value={hero.link} disabled={!manage} onChange={e=>setHero({...hero,link:e.target.value})} placeholder="/designs"/></label>
      </div>}
    </section>
    <section className="adm-panel"><h2>About page</h2>
      <p className="adm-muted">Plain text. A blank line starts a new paragraph. Empty = the built-in About text.</p>
      <textarea className="adm-textarea" rows={8} maxLength={5000} value={about} disabled={!manage} onChange={e=>setAbout(e.target.value)}/>
    </section>
    <section className="adm-panel"><h2>FAQ</h2>
      <p className="adm-muted">Empty = the built-in FAQ. Answers are plain text.</p>
      {faq.map((f,i)=><div key={i} className="adm-faqrow">
        <input type="text" maxLength={200} placeholder="Question" value={f.q} disabled={!manage} onChange={e=>setFaq(x=>x.map((y,j)=>j===i?{...y,q:e.target.value}:y))}/>
        <textarea rows={2} maxLength={2000} placeholder="Answer" value={f.a} disabled={!manage} onChange={e=>setFaq(x=>x.map((y,j)=>j===i?{...y,a:e.target.value}:y))}/>
        {manage&&<button type="button" className="adm-light" onClick={()=>setFaq(x=>x.filter((_,j)=>j!==i))} aria-label="Remove question"><Trash2 size={14}/></button>}
      </div>)}
      {manage&&faq.length<40&&<button type="button" className="adm-light" onClick={()=>setFaq(x=>[...x,{q:'',a:''}])}><Plus size={14}/> Add question</button>}
    </section>
    <section className="adm-panel"><h2>Size guide</h2>
      <p className="adm-muted">Chest width and body length in inches, measured flat. Shown on the design page for the chosen product. Leave a size empty to hide it.</p>
      <div className="adm-tabs" style={{marginBottom:12}}>{CHART_TYPES.map(([k,l])=><button type="button" key={k} className={type===k?'active':''} onClick={()=>setType(k)}>{l}</button>)}</div>
      <div className="adm-scroll"><table className="adm-table"><thead><tr><th>Size</th><th>{chartLabels(type)[0]}</th><th>{chartLabels(type)[1]}</th></tr></thead><tbody>
        {rowsFor(type).map(r=><tr key={r.size}><td><b>{r.size}</b></td>
          <td><span className="adm-inline"><input type="number" min="0" max="99" step="0.5" value={r.chest||''} disabled={!manage} onChange={e=>setCell(r.size,'chest',e.target.value)}/></span></td>
          <td><span className="adm-inline"><input type="number" min="0" max="99" step="0.5" value={r.length||''} disabled={!manage} onChange={e=>setCell(r.size,'length',e.target.value)}/></span></td></tr>)}
      </tbody></table></div>
      <p className="adm-muted">The numbers filled in at setup are typical unisex sizes. Check them against your blank shirts.</p>
    </section>
    {a.error&&<div className="adm-error">{a.error}</div>}
    {saved&&<div className="adm-notice">Content saved. The store shows it from the next page load.</div>}
    {manage&&<div><button className="adm-purple" type="submit" disabled={a.busy}><Save size={16}/> {a.busy?'Saving…':'Save content'}</button></div>}
  </form>;
}
