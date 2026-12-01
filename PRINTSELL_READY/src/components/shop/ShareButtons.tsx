'use client';
// Share this design: copy link, WhatsApp, Facebook, Pinterest, X. Plain links (no tracking scripts).
import {useEffect,useState} from 'react';
import {Link2,Check} from 'lucide-react';

export function ShareButtons({title,image}:{title:string;image?:string|null}){
  const [url,setUrl]=useState(''),[copied,setCopied]=useState(false);
  useEffect(()=>{setUrl(window.location.origin+window.location.pathname)},[]);
  if(!url)return null;
  const u=encodeURIComponent(url),t=encodeURIComponent(title+' | PrintSteez');
  const links:[string,string][]=[
    ['WhatsApp','https://wa.me/?text='+t+'%20'+u],
    ['Facebook','https://www.facebook.com/sharer/sharer.php?u='+u],
    ['Pinterest','https://pinterest.com/pin/create/button/?url='+u+'&description='+t+(image?'&media='+encodeURIComponent(image):'')],
    ['X','https://twitter.com/intent/tweet?url='+u+'&text='+t],
  ];
  async function copy(){try{await navigator.clipboard.writeText(url);setCopied(true);setTimeout(()=>setCopied(false),2000)}catch{}}
  return <div className="sh-share" aria-label="Share this design">
    <span>Share:</span>
    <button type="button" onClick={copy}>{copied?<Check aria-hidden="true"/>:<Link2 aria-hidden="true"/>}{copied?'Copied':'Copy link'}</button>
    {links.map(([name,href])=><a key={name} href={href} target="_blank" rel="noopener noreferrer" aria-label={'Share on '+name+' (opens in a new tab)'}>{name}</a>)}
  </div>;
}
