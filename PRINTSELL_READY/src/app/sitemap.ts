// sitemap.xml for Google: home, listings, interests, collections, every published design and the help pages.
import type {MetadataRoute} from 'next';
import {SITE_URL,apiGet} from '@/lib/seo';
import {INFO_PAGES} from '@/lib/routes';

export const revalidate=3600; // rebuilt at most once an hour

export default async function sitemap():Promise<MetadataRoute.Sitemap>{
  const data=await apiGet<{designs:{code:string;updated:string|null}[];categories:{slug:string;interest:boolean}[];collections:string[]}>('/sitemap-data');
  const fixed:MetadataRoute.Sitemap=[
    {url:SITE_URL+'/',changeFrequency:'daily',priority:1},
    {url:SITE_URL+'/designs',changeFrequency:'daily',priority:.9},
    {url:SITE_URL+'/designs?sort=newest',changeFrequency:'daily',priority:.7},
    {url:SITE_URL+'/find',changeFrequency:'weekly',priority:.5},
    ...INFO_PAGES.map(p=>({url:SITE_URL+'/'+p,changeFrequency:'monthly' as const,priority:.3})),
  ];
  if(!data)return fixed;
  return [...fixed,
    ...data.categories.filter(c=>c.interest).map(c=>({url:SITE_URL+'/designs?category='+encodeURIComponent(c.slug),changeFrequency:'daily' as const,priority:.8})),
    ...data.collections.map(s=>({url:SITE_URL+'/collections/'+s,changeFrequency:'weekly' as const,priority:.7})),
    ...data.designs.map(d=>({url:SITE_URL+'/designs/'+d.code,lastModified:d.updated?new Date(d.updated):undefined,changeFrequency:'weekly' as const,priority:.6})),
  ];
}
