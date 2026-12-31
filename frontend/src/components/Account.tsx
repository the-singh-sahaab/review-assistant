import { useEffect, useState } from 'react'
import type { Session, SupabaseClient } from '@supabase/supabase-js'
// Static (not dynamic) import: on Hugging Face Spaces the bundle is served from a
// CDN whose unsigned sibling-chunk URLs refuse dynamic imports. See DEPLOYMENT.md.
import { createClient } from '@supabase/supabase-js'
import { API_BASE, api, authorize } from '../api'
import { browserName, connectBrowser } from '../api/browserModel'
import { LoaderCircle } from 'lucide-react'
import App from '../App'

export type Profile = { name:string; email:string; logout():Promise<void>; edit():Promise<void> }

export default function Account() {
  const [local,setLocal] = useState(false)
  const [auth,setAuth] = useState<SupabaseClient>()
  const [profile,setProfile] = useState<Profile>()
  const [email,setEmail] = useState('')
  const [password,setPassword] = useState('')
  const [notice,setNotice] = useState('Connecting to the server… the first wake-up can take a minute')
  const [models,setModels] = useState<string[]>()
  const [busy,setBusy] = useState(false)
  useEffect(() => {
    let dispose: (()=>void) | undefined
    let stage = 'server config'
    async function init() {
      // Free servers sleep when idle; retry a few times so wake-up is invisible.
      let config: any
      for (let attempt = 1; attempt <= 3; attempt++) {
        const controller = new AbortController()
        const timer = setTimeout(() => controller.abort(), 60000)
        try {
          config = await (await fetch(API_BASE + '/api/config', {signal: controller.signal})).json()
          break
        } catch (e) {
          if (attempt === 3) throw e
          setNotice(`Connecting to the server… waking it up (attempt ${attempt + 1} of 3)`)
          await new Promise(resolve => setTimeout(resolve, 3000))
        } finally {
          clearTimeout(timer)
        }
      }
      if (!config.pilot) return setLocal(true)
      if (!config.ready) return setNotice('The private pilot is awaiting server configuration.')
      stage = 'sign-in setup'
      const client = createClient(config.url,config.key)
      setAuth(client)
      setNotice('')
      let active = ''
      async function sessionChanged(session:Session|null) {
        if(!session) {
          if(active) location.reload()
          return
        }
        const {user,access_token} = session
        if(active && active !== user.id) return location.reload()
        authorize(access_token)
        const first = !active
        active = user.id
        try {
          await api.session()
          if(!first) return
          const status = await api.health()
          const name = user.user_metadata.display_name || user.user_metadata.full_name || user.email
          const logout = async () => {
            await api.logout().catch(()=>undefined)
            await client.auth.signOut({scope:'local'})
            location.reload()
          }
          const edit = async () => {
            const display_name = prompt('Display name', name)?.trim().slice(0,60)
            if(!display_name) return
            const result = await client.auth.updateUser({data:{display_name}})
            if(result.error) return alert(result.error.message)
            setProfile(p => p && {...p,name:display_name})
          }
          if(!user.user_metadata.onboarded || status.model === browserName || status.state === 'missing')
            setModels(status.models)
          setNotice('')
          setProfile({name,email:user.email!,logout,edit})
        } catch(e) {
          setNotice((e as Error).message)
        }
      }
      const {data} = client.auth.onAuthStateChange((_event, session) => {void sessionChanged(session)})
      dispose = () => data.subscription.unsubscribe()
    }
    init().catch((e)=>{console.error('[litflow] startup failed during', stage, e); setNotice('Could not reach the server yet (' + stage + ': ' + String((e as Error)?.message || e).slice(0,90) + '). The free server may be waking up — wait a minute and reload the page.')})
    return () => dispose?.()
  },[])

  async function choose(model:string) {
    setBusy(true)
    try {
      if(model === browserName) await connectBrowser(setNotice)
      await api.selectModel(model)
      await auth!.auth.updateUser({data:{onboarded:true}})
      setModels(undefined)
    } catch(e) {setNotice((e as Error).message)}
    finally {setBusy(false)}
  }

  if(local) return <App/>
  if(profile && !models) return <App profile={profile}/>
  return <main className="min-h-screen grid place-items-center p-6">
    <div className="w-full max-w-md space-y-6 rounded-lg glass-float p-8">
      <img src="/mark.svg" width={40} alt=""/>
      <h1 className="text-title font-semibold">{models ? 'Choose your model' : 'Sign in to LitFlow'}</h1>
      {models ? <>
        <p>PDFs, the search index, saved conversations and drafts are stored in your online workspace. Hosted models run on our server.</p>
        <p className="text-dim">Browser mode runs generation on this device using WebGPU. It downloads about 1 GB once, subject to browser cache eviction. Prompts and outputs still pass through the workspace server.</p>
        {models.map(m => <button key={m} className="btn w-full" disabled={busy} onClick={()=>choose(m)}>
          {m===browserName ? m : `Hosted · ${m}`}
        </button>)}
        <button className="text-btn" onClick={profile?.logout}>Sign out</button>
      </> : auth && <>
        <p className="text-dim">Use your invited email address to access your research workspace.</p>
        <form className="space-y-4" onSubmit={async e=>{
          e.preventDefault()
          const result = await auth.auth.signInWithOtp({email,options:{emailRedirectTo:location.origin}})
          setNotice(result.error?.message || 'Check your email for a sign-in link.')
        }}>
          <input className="field" required type="email" placeholder="Email address" aria-label="Email" value={email} onChange={e=>setEmail(e.target.value)}/>
          <input className="field" type="password" placeholder="Password (only if you set one)" aria-label="Password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/>
          <button className="btn btn-main w-full">Email me a sign-in link</button>
          <button type="button" className="btn w-full" onClick={async()=>{
            if(!password) return setNotice('Type your password above, or use the email link instead.')
            const result = await auth.auth.signInWithPassword({email,password})
            if(result.error) setNotice(result.error.message + ' — if you have no password yet, create one in Supabase under Authentication → Users.')
          }}>Sign in with password</button>
        </form>
{/* Google button removed: the Supabase Google provider is disabled, so it lands on a JSON error page. Re-add once the provider is enabled. */}
        {notice && <button className="text-btn" onClick={async()=>{await auth.auth.signOut({scope:'local'});location.reload()}}>Reset sign-in</button>}
      </>}
      <p role="status" className="text-dim flex items-center gap-2">{notice && (notice.includes('Connecting') || notice.includes('waking')) && <LoaderCircle className="animate-spin shrink-0" size={16}/>}{notice}</p>
    </div>
  </main>
}
