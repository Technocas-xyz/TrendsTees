"use client";
// Forgot password, reset password and newsletter unsubscribe: small one-card pages that use the auth styles.
import {useState} from 'react';
import Link from 'next/link';
import {AlertCircle,CheckCircle2,LockKeyhole,Mail} from 'lucide-react';
import {forgotPassword,resetPassword,unsubscribeNewsletter} from '@/lib/api';
import {Logo} from './home/Logo';
import './auth.css';
const EMAIL_RE=/^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const msg=(e:unknown)=>e instanceof Error?e.message:'Something went wrong. Try again.';
function Card({title,sub,children}:{title:string;sub?:string;children:React.ReactNode}){
  return <main className="auth-shell auth-customer" style={{gridTemplateColumns:'1fr'}}><section className="auth-side"><div className="auth-card">
    <div className="auth-mobile-logo" style={{display:'block'}}><Logo/></div>
    <h1>{title}</h1>{sub&&<p className="auth-subtitle">{sub}</p>}{children}
    <Link className="auth-home" href="/login">Back to sign in</Link>
  </div></section></main>;
}
const Done=({text}:{text:string})=><div role="status" style={{display:'flex',gap:10,alignItems:'center',margin:'16px 0'}}><CheckCircle2 size={20} aria-hidden="true"/><span>{text}</span></div>;
const Err=({text}:{text:string})=>text?<div className="auth-error" role="alert"><AlertCircle size={17} aria-hidden="true"/><span>{text}</span></div>:null;

export function ForgotPasswordPage(){
  const [email,setEmail]=useState(''),[done,setDone]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:React.FormEvent){
    e.preventDefault();
    if(!EMAIL_RE.test(email.trim())){setError('Please enter a valid email address.');return}
    setBusy(true);setError('');
    try{setDone((await forgotPassword(email.trim())).message)}catch(err){setError(msg(err))}finally{setBusy(false)}
  }
  return <Card title="Forgot your password?" sub="Enter your email and we will send you a link to choose a new one.">
    {done?<Done text={done}/>:<form onSubmit={submit} noValidate>
      <div className="auth-field"><label htmlFor="fp-email">Email address</label><div className="auth-input"><Mail size={18} aria-hidden="true"/><input id="fp-email" type="email" autoComplete="email" maxLength={254} value={email} onChange={e=>{setEmail(e.target.value);setError('')}} placeholder="you@example.com" disabled={busy}/></div></div>
      <Err text={error}/>
      <button className="ps-btn ps-btn-purple auth-submit" type="submit" disabled={busy}>{busy?'Sending…':'Send reset link'}</button>
    </form>}
  </Card>;
}

export function ResetPasswordPage({token}:{token:string}){
  const [password,setPassword]=useState(''),[confirm,setConfirm]=useState(''),[done,setDone]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:React.FormEvent){
    e.preventDefault();
    if(password.length<12){setError('Use at least 12 characters.');return}
    if(password!==confirm){setError('Passwords do not match.');return}
    setBusy(true);setError('');
    try{setDone((await resetPassword(token,password)).message)}catch(err){setError(msg(err))}finally{setBusy(false)}
  }
  if(!token)return <Card title="Reset link missing"><Err text="This reset link is not valid. Ask for a new one."/><Link className="auth-home" href="/forgot-password">Request a new link</Link></Card>;
  return <Card title="Choose a new password" sub="Use at least 12 characters.">
    {done?<><Done text={done}/><Link className="ps-btn ps-btn-purple auth-submit" href="/login">Sign in</Link></>:<form onSubmit={submit} noValidate>
      <div className="auth-field"><label htmlFor="rp-pass">New password</label><div className="auth-input"><LockKeyhole size={18} aria-hidden="true"/><input id="rp-pass" type="password" autoComplete="new-password" maxLength={128} value={password} onChange={e=>{setPassword(e.target.value);setError('')}} disabled={busy}/></div></div>
      <div className="auth-field"><label htmlFor="rp-confirm">Repeat password</label><div className="auth-input"><LockKeyhole size={18} aria-hidden="true"/><input id="rp-confirm" type="password" autoComplete="new-password" maxLength={128} value={confirm} onChange={e=>{setConfirm(e.target.value);setError('')}} disabled={busy}/></div></div>
      <Err text={error}/>
      <button className="ps-btn ps-btn-purple auth-submit" type="submit" disabled={busy}>{busy?'Saving…':'Change password'}</button>
    </form>}
  </Card>;
}

export function UnsubscribePage({token}:{token:string}){
  const [done,setDone]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function go(){setBusy(true);setError('');try{setDone((await unsubscribeNewsletter(token)).message)}catch(err){setError(msg(err))}finally{setBusy(false)}}
  return <Card title="Unsubscribe" sub="Stop getting PrintSteez news and deals by email.">
    {done?<Done text={done}/>:<><Err text={error||(token?'':'This unsubscribe link is not valid.')}/>{token&&<button className="ps-btn ps-btn-purple auth-submit" type="button" onClick={go} disabled={busy}>{busy?'Please wait…':'Unsubscribe me'}</button>}</>}
  </Card>;
}
