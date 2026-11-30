import {ResetPasswordPage} from '@/components/AuthPages';
export const metadata={title:'Reset password | PrintSteez'};
export default async function Page({searchParams}:{searchParams:Promise<{token?:string|string[]}>}){const t=(await searchParams).token;return <ResetPasswordPage token={Array.isArray(t)?t[0]:t||''}/>;}

