'use client';
// Account > Addresses: saved shipping addresses (up to 10). The default one fills the checkout form.
import {useEffect,useState} from 'react';
import {getMyAddresses,addMyAddress,updateMyAddress,deleteMyAddress,getStates,getCities,type ApiAddress,type ApiSavedAddressBody,type ApiState} from '@/lib/api';

const blank:ApiSavedAddressBody={address_label:'Home',recipient_name:'',phone_number:'',line_1:'',line_2:'',city:'',state_region:'',postal_code:'',country_code:'US',is_default_shipping:false};
const input:React.CSSProperties={width:'100%',height:42,border:'1px solid #e5e7eb',borderRadius:8,padding:'0 12px',font:'inherit',marginTop:6};
const errText=(e:unknown)=>e instanceof Error?e.message:String(e);

export function AddressesSection(){
  const [list,setList]=useState<ApiAddress[]|null>(null),[edit,setEdit]=useState<{id:number|null;body:ApiSavedAddressBody}|null>(null);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[states,setStates]=useState<ApiState[]>([]),[cities,setCities]=useState<string[]>([]);
  // City list of the chosen state (same lists as checkout), loaded when the state changes
  const stateName=edit?.body.state_region||'';
  useEffect(()=>{const st=states.find(x=>x.state_name===stateName);setCities([]);if(!st)return;let live=true;
    getCities(st.state_id).then(c=>{if(live)setCities(c.map(x=>x.city_name))}).catch(()=>{});return()=>{live=false}},[stateName,states]);
  useEffect(()=>{getMyAddresses().then(setList).catch(e=>setError(errText(e)));getStates('US').then(setStates).catch(()=>{})},[]);
  async function run(fn:()=>Promise<ApiAddress[]>){setBusy(true);setError('');try{setList(await fn());setEdit(null)}catch(e){setError(errText(e))}finally{setBusy(false)}}
  function save(e:React.FormEvent){e.preventDefault();if(!edit)return;const b={...edit.body,line_2:edit.body.line_2||null};
    if(!/^\d{5}(-\d{4})?$/.test(b.postal_code.trim())){setError('Please enter a valid US ZIP code.');return}
    const city=cities.find(c=>c.toLowerCase()===b.city.trim().toLowerCase());
    if(!city){setError('Please choose a city from the list for '+(b.state_region||'the state')+'.');return}
    b.city=city;
    run(()=>edit.id===null?addMyAddress(b):updateMyAddress(edit.id,b))}
  const set=(k:keyof ApiSavedAddressBody,v:string|boolean)=>setEdit(x=>x&&{...x,body:{...x.body,[k]:v}});
  return <section className="acc-card">
    <h2>Saved addresses</h2>
    <p className="acc-muted">Your default address fills in the checkout form. You can save up to 10.</p>
    {error&&<p className="error" role="alert">{error}</p>}
    {!list?<p className="acc-muted">Loading…</p>:list.length===0&&!edit?<p className="acc-muted">No saved addresses yet. Addresses are also saved when you check out.</p>:
      <div className="acc-addr-list">{list.map(a=><div key={a.address_id} className="acc-addr">
        <b>{a.address_label}{a.is_default_shipping&&<span className="acc-addr-default">Default</span>}</b>
        <span>{a.recipient_name}<br/>{a.line_1}{a.line_2?', '+a.line_2:''}<br/>{a.city}, {a.state_region} {a.postal_code}</span>
        <div><button className="acc-outline" onClick={()=>setEdit({id:a.address_id,body:{...a,line_2:a.line_2||''}})}>Edit</button>
          {!a.is_default_shipping&&<button className="acc-outline" disabled={busy} onClick={()=>run(()=>updateMyAddress(a.address_id,{...a,is_default_shipping:true}))}>Make default</button>}
          <button className="acc-outline" disabled={busy} onClick={()=>{if(confirm('Delete this address?'))run(()=>deleteMyAddress(a.address_id))}}>Delete</button></div>
      </div>)}</div>}
    {edit?<form onSubmit={save} className="acc-addr-form">
      <div className="acc-addr-grid">
        <label>Label<input style={input} value={edit.body.address_label} maxLength={60} required onChange={e=>set('address_label',e.target.value)} placeholder="Home, Work…"/></label>
        <label>Full name<input style={input} value={edit.body.recipient_name} maxLength={150} required onChange={e=>set('recipient_name',e.target.value)}/></label>
        <label>Address<input style={input} value={edit.body.line_1} maxLength={200} required onChange={e=>set('line_1',e.target.value)}/></label>
        <label>Apartment, suite (optional)<input style={input} value={edit.body.line_2||''} maxLength={200} onChange={e=>set('line_2',e.target.value)}/></label>
        <label>Country<select style={input} value="US" disabled><option value="US">United States</option></select></label>
        <label>State<select style={input} value={edit.body.state_region} required onChange={e=>setEdit(x=>x&&{...x,body:{...x.body,state_region:e.target.value,city:''}})}><option value="">Choose a state…</option>{states.map(s=><option key={s.state_id} value={s.state_name}>{s.state_name}</option>)}</select></label>
        <label>City<input style={input} list="acc-city-list" value={edit.body.city} maxLength={100} required disabled={!edit.body.state_region} placeholder={edit.body.state_region?(cities.length?'Start typing, then pick from the list':'Loading cities…'):'Choose a state first'} onChange={e=>set('city',e.target.value)}/>
          <datalist id="acc-city-list">{cities.map(c=><option key={c} value={c}/>)}</datalist></label>
        <label>ZIP code<input style={input} value={edit.body.postal_code} maxLength={10} required onChange={e=>set('postal_code',e.target.value)}/></label>
        <label>Phone (optional)<input style={input} value={edit.body.phone_number} maxLength={40} onChange={e=>set('phone_number',e.target.value)}/></label>
      </div>
      <label className="acc-check"><input type="checkbox" checked={edit.body.is_default_shipping} onChange={e=>set('is_default_shipping',e.target.checked)}/> Use as my default address</label>
      <div className="acc-addr-actions"><button className="acc-primary" type="submit" disabled={busy}>{busy?'Saving…':'Save address'}</button><button className="acc-outline" type="button" onClick={()=>setEdit(null)}>Cancel</button></div>
    </form>:<button className="acc-primary" style={{marginTop:14}} onClick={()=>setEdit({id:null,body:blank})} disabled={!!list&&list.length>=10}>Add address</button>}
  </section>;
}
