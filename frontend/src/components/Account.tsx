import { useEffect, useRef, useState } from 'react'
import type { Session, SupabaseClient } from '@supabase/supabase-js'
// Static (not dynamic) import: on Hugging Face Spaces the bundle is served from a
// CDN whose unsigned sibling-chunk URLs refuse dynamic imports. See DEPLOYMENT.md.
import { createClient } from '@supabase/supabase-js'
import { API_BASE, api, authorize, openDemo } from '../api'
import App from '../App'
import { DEMO_HASH } from './AboutDemo'

export type Profile = { name: string; email: string; logout(): Promise<void>; edit(): Promise<void> }

interface Config {
  pilot: boolean
  ready?: boolean
  url?: string
  key?: string
}
const CONFIG = 'litflow-config'

/** Public sign-in settings from the last visit, so a reload never waits for a sleeping server. */
function remembered(): Config | undefined {
  try {
    const config: Config = JSON.parse(localStorage.getItem(CONFIG) ?? '')
    return config.pilot && config.ready && config.url && config.key ? config : undefined
  } catch {
    return undefined
  }
}

async function fetchConfig(waiting: (notice: string) => void): Promise<Config> {
  const slow = setTimeout(() => waiting('Waking the server. This can take up to a minute.'), 3000)
  try {
    for (let attempt = 1; ; attempt++) {
      try {
        const response = await fetch(API_BASE + '/api/config', { signal: AbortSignal.timeout(60000) })
        const config: Config = await response.json()
        if (config.pilot) localStorage.setItem(CONFIG, JSON.stringify(config))
        return config
      } catch (error) {
        if (attempt === 3) throw error
        await new Promise((resolve) => setTimeout(resolve, 3000))
      }
    }
  } finally {
    clearTimeout(slow)
  }
}

/** Decide between the local app, the sign-in form and a signed-in workspace. */
export default function Account() {
  const [view, setView] = useState<'starting' | 'local' | 'signin' | 'app' | 'demo'>('starting')
  const [client, setClient] = useState<SupabaseClient>()
  const [profile, setProfile] = useState<Profile>()
  const [notice, setNotice] = useState('')
  const [stuck, setStuck] = useState(false)
  const user = useRef('')
  const demoing = useRef(false)

  function startDemo() {
    setNotice('')
    // Set first, so a late reply from the server cannot replace the demo while it loads.
    demoing.current = true
    openDemo().then(() => {
      // Makes the demo linkable, and a reload stay in it.
      history.replaceState(null, '', DEMO_HASH)
      setView('demo')
    }).catch((error: Error) => {
      demoing.current = false
      setStuck(true)
      setNotice(error.message)
    })
  }

  useEffect(() => {
    if (location.hash === DEMO_HASH) return startDemo()
    let dispose: (() => void) | undefined

    function listen(config: Config) {
      const auth = createClient(config.url!, config.key!)
      setClient(auth)
      const { data } = auth.auth.onAuthStateChange((_event, session) => {
        // Supabase holds a lock during this callback, so anything that calls it back must wait.
        setTimeout(() => signedIn(auth, session))
      })
      dispose = () => data.subscription.unsubscribe()
    }

    function signedIn(auth: SupabaseClient, session: Session | null) {
      if (demoing.current) return
      if (!session) {
        if (user.current) location.reload()
        else setView('signin')
        return
      }
      if (user.current && user.current !== session.user.id) return location.reload()
      authorize(session.access_token)
      if (!user.current) {
        user.current = session.user.id
        const { display_name, full_name } = session.user.user_metadata
        const name = display_name || full_name || session.user.email
        setProfile({
          name,
          email: session.user.email!,
          async logout() {
            await api.logout().catch(() => undefined)
            await auth.auth.signOut({ scope: 'local' })
            location.reload()
          },
          async edit() {
            const chosen = prompt('Display name', name)?.trim().slice(0, 60)
            if (!chosen) return
            const result = await auth.auth.updateUser({ data: { display_name: chosen } })
            if (result.error) return alert(result.error.message)
            setProfile((p) => p && { ...p, name: chosen })
          },
        })
        // Open the workspace at once. The server still checks every request it receives.
        setView('app')
      }
      // Gives PDF and image links a cookie. Only a refusal matters here; the app reports outages.
      api.session().catch((error: Error) => {
        if (error.cause !== 401 && error.cause !== 403) return
        user.current = ''
        setProfile(undefined)
        setNotice(error.message)
        setView('signin')
      })
    }

    const known = remembered()
    if (known) listen(known)
    fetchConfig(known ? () => undefined : setNotice).then((config) => {
      if (known) {
        if (config.url !== known.url || config.key !== known.key) location.reload()
      } else if (demoing.current) return
      else if (!config.pilot) setView('local')
      else if (!config.ready) setNotice('LitFlow is not fully set up on the server yet.')
      else {
        setNotice('')
        listen(config)
      }
    }).catch(() => {
      if (known) return
      setStuck(true)
      setNotice("Can't reach the backend. Please try again later.")
    })
    return () => dispose?.()
  }, [])

  if (view === 'local') return <App />
  if (view === 'demo') return <App />
  if (view === 'app') return <App profile={profile} />
  if (view === 'signin') return <SignIn client={client!} notice={notice} demo={startDemo} />
  return (
    <main className="grid min-h-screen place-items-center p-6 text-center text-dim">
      <div className="space-y-4">
        {!stuck && <div className="boot-spin mx-auto" />}
        <p className="text-lead text-ink">{stuck ? 'LitFlow could not open' : 'Opening LitFlow'}</p>
        <p role="status" className="min-h-6">{notice}</p>
        <div className="flex justify-center gap-2">
          {stuck && <button className="btn" onClick={() => location.reload()}>Try again</button>}
          {!!notice && API_BASE && <button className="btn btn-main" onClick={startDemo}>See a demo</button>}
        </div>
      </div>
    </main>
  )
}

function SignIn({ client, notice: initial, demo }: { client: SupabaseClient; notice: string; demo(): void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [notice, setNotice] = useState(initial)
  async function sendLink() {
    const { error } = await client.auth.signInWithOtp({ email, options: { emailRedirectTo: location.origin } })
    setNotice(error?.message || 'Check your email for a sign-in link.')
  }
  async function usePassword() {
    if (!password) return setNotice('Type your password above, or use the email link instead.')
    const { error } = await client.auth.signInWithPassword({ email, password })
    if (error) setNotice(error.message)
  }
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <div className="glass-float w-full max-w-md space-y-6 rounded-lg p-8">
        <img src="/mark.svg" width={40} alt="" />
        <div className="space-y-2">
          <h1 className="text-title font-semibold">Sign in to LitFlow</h1>
          <p className="text-dim">Use your invited email address to open your research workspace.</p>
        </div>
        <form className="space-y-4" onSubmit={(e) => {
          e.preventDefault()
          void (password ? usePassword() : sendLink())
        }}>
          <input className="field" required type="email" placeholder="Email address" aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <input className="field" type="password" placeholder="Password (only if you set one)" aria-label="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <button className="btn btn-main w-full">{password ? 'Sign in with password' : 'Email me a sign-in link'}</button>
        </form>
        {notice && <p role="status" className="text-dim">{notice}</p>}
        <div className="space-y-4 border-t border-line pt-6">
          <p className="text-dim">No invitation? Look around with six sample papers. No account needed.</p>
          <button className="btn w-full" onClick={demo}>See a demo</button>
        </div>
      </div>
    </main>
  )
}
