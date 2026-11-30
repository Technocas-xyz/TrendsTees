import {UnsubscribePage} from '@/components/AuthPages';
export const metadata={title:'Unsubscribe | PrintSteez'};
export default async function Page({searchParams}:{searchParams:Promise<{token?:string|string[]}>}){const t=(await searchParams).token;return <UnsubscribePage token={Array.isArray(t)?t[0]:t||''}/>;}

