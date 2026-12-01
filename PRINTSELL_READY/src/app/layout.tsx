import type { Metadata } from 'next';
import { Poppins } from 'next/font/google';
import './globals.css';
import '@/components/home/home.css';
import '@/components/listing/listing.css';
import '@/components/pages/pages.css';
import '@/components/shop/shop.css';
import {STORE_NAME} from '@/lib/config';
import {StoreProvider} from '@/lib/store';
import {SITE_URL,DEFAULT_DESCRIPTION} from '@/lib/seo';
// Poppins is downloaded at build time and served from this site. It sets --font-poppins, which --ps-font (home.css) uses everywhere.
const poppins = Poppins({subsets:['latin'],weight:['400','500','600','700','800','900'],variable:'--font-poppins',display:'swap'});
export const metadata: Metadata = {metadataBase:new URL(SITE_URL),title:STORE_NAME+' | Graphic Tees With Real Style',description:DEFAULT_DESCRIPTION,openGraph:{siteName:STORE_NAME,type:'website'},twitter:{card:'summary'}};
export default function RootLayout({children}:{children:React.ReactNode}) {return <html lang="en" className={poppins.variable}><body><StoreProvider>{children}</StoreProvider></body></html>}
