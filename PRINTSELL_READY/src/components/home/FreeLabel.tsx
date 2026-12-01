'use client';
// Free-shipping amount from admin > Settings (falls back to config.ts)
import {useStore} from '@/lib/store';
export function FreeLabel(){return <>{useStore().freeLabel}</>}
