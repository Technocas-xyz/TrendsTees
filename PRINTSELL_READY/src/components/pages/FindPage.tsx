'use client';
// /find: everything in the store on one page, A-Z (interests with their niches, collections, popular tags)
import Link from 'next/link';
import {getDirectory} from '@/lib/api';
import {useApi} from '@/components/home/useApi';
import {SectionError} from '@/components/home/HomeSections';

export function FindPage(){
  const d=useApi(getDirectory,'directory');
  return <main className="pg-page">
    <div className="pg-wrap">
      <nav className="pg-crumb" aria-label="Breadcrumb"><Link href="/">Home</Link><span aria-hidden="true">›</span><span>Browse A–Z</span></nav>
      <header className="pg-head"><h1>Browse A–Z</h1><p className="pg-lead">Every interest, niche, collection and popular tag in the store.</p></header>
      {!d.data?(d.error?<SectionError error={d.error} retry={d.retry}/>:<p className="pg-lead">Loading…</p>):<>
        <section className="pg-card pg-find">
          <h2>Interests</h2>
          <div className="pg-find-grid">{d.data.interests.map(i=><div key={i.slug}>
            <Link className="pg-find-main" href={'/designs?category='+encodeURIComponent(i.slug)}>{i.name} <small>({i.designs})</small></Link>
            {i.niches.length>0&&<ul>{i.niches.map(n=><li key={n.slug}><Link href={'/designs?category='+encodeURIComponent(i.slug)+'&niche='+encodeURIComponent(n.slug)}>{n.name} <small>({n.designs})</small></Link></li>)}</ul>}
          </div>)}</div>
        </section>
        {d.data.collections.length>0&&<section className="pg-card pg-find"><h2>Collections</h2>
          <div className="pg-find-tags">{d.data.collections.map(c=><Link key={c.slug} href={'/collections/'+c.slug}>{c.name}</Link>)}</div></section>}
        {d.data.tags.length>0&&<section className="pg-card pg-find"><h2>Popular tags</h2>
          <div className="pg-find-tags">{d.data.tags.map(t=><Link key={t.tag} href={'/tag/'+encodeURIComponent(t.tag)}>#{t.tag} <small>{t.designs}</small></Link>)}</div></section>}
      </>}
    </div>
  </main>;
}
