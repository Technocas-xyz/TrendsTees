// robots.txt: private pages (admin, account, cart, checkout) are not crawled; points Google to the sitemap
import type {MetadataRoute} from 'next';
import {SITE_URL} from '@/lib/seo';

export default function robots():MetadataRoute.Robots{
  return {rules:[{userAgent:'*',allow:'/',disallow:['/admin','/admin-login','/account','/cart','/checkout','/wishlist','/track-order','/login','/signup','/forgot-password','/reset-password','/unsubscribe']}],sitemap:SITE_URL+'/sitemap.xml'};
}
