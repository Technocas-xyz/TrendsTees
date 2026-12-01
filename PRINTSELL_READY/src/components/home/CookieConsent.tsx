'use client';
// Cookie banner. Analytics (Google Analytics) and the Meta Pixel load ONLY after "Accept", and only when their IDs are set
// at build time (NEXT_PUBLIC_GA_ID, NEXT_PUBLIC_META_PIXEL_ID). The choice is kept in this browser; the footer link
// "Cookie settings" opens the banner again.
import {useEffect,useState} from 'react';
import Link from 'next/link';
import Script from 'next/script';

const KEY='ps-cookie-consent';
const GA_ID=process.env.NEXT_PUBLIC_GA_ID||'';
const PIXEL_ID=process.env.NEXT_PUBLIC_META_PIXEL_ID||'';
const SAFE_ID=/^[A-Za-z0-9-]{4,40}$/; // only plain ids go into the scripts below
export const openCookieSettings=()=>window.dispatchEvent(new Event('ps-cookie-settings'));

function read(){try{return localStorage.getItem(KEY)}catch{return null}}

export function CookieConsent(){
  const [choice,setChoice]=useState<string|null>('pending'),[open,setOpen]=useState(false);
  useEffect(()=>{
    const c=read();setChoice(c);setOpen(!c);
    const show=()=>setOpen(true);
    window.addEventListener('ps-cookie-settings',show);
    return()=>window.removeEventListener('ps-cookie-settings',show);
  },[]);
  function save(c:'accepted'|'rejected'){
    try{localStorage.setItem(KEY,c)}catch{}
    // turning tracking off after it was on needs a reload so the scripts are gone
    if(choice==='accepted'&&c==='rejected'){window.location.reload();return}
    setChoice(c);setOpen(false);
  }
  const ga=choice==='accepted'&&SAFE_ID.test(GA_ID),px=choice==='accepted'&&SAFE_ID.test(PIXEL_ID);
  return <>
    {ga&&<><Script src={'https://www.googletagmanager.com/gtag/js?id='+GA_ID} strategy="afterInteractive"/>
      <Script id="ps-ga" strategy="afterInteractive">{`window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config','${GA_ID}');`}</Script></>}
    {px&&<Script id="ps-pixel" strategy="afterInteractive">{`!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');fbq('init','${PIXEL_ID}');fbq('track','PageView');`}</Script>}
    {open&&<div className="ps-cookie" role="dialog" aria-live="polite" aria-label="Cookie choice">
      <p>We use a sign-in cookie to run the shop. With your OK we also use analytics and ad cookies to see what people like and measure our ads. <Link href="/cookies">Cookie Policy</Link></p>
      <div><button className="ps-cookie-no" onClick={()=>save('rejected')}>Reject</button><button className="ps-cookie-yes" onClick={()=>save('accepted')}>Accept</button></div>
    </div>}
  </>;
}
