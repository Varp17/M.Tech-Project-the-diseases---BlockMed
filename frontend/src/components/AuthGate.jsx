import { useCallback, useEffect, useState } from 'react'
import { BrainCircuit, Eye, EyeOff, LockKeyhole, LogIn, UserPlus } from 'lucide-react'
import { createLatestRequest, jsonPost, onSessionExpired, requestJson, setClientSession } from '../api'

export default function AuthGate({ children }) {
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [logoutPending, setLogoutPending] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmation, setShowConfirmation] = useState(false)
  const [requests] = useState(createLatestRequest)

  const applySession = useCallback(next => {
    setClientSession(next)
    setSession(next)
    setPassword('')
    setConfirmation('')
  }, [])
  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    const result = await requests.run(signal => requestJson('/api/auth/session', { signal, publicAuth: true }))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    applySession(result.data)
  }, [applySession, requests])

  useEffect(() => {
    const unsubscribe = onSessionExpired(() => {
      requests.cancel()
      setSession(previous => ({ ...previous, authenticated: false, user: null, csrf_token: null }))
      setPassword('')
      setConfirmation('')
      setSubmitting(false)
      setLogoutPending(false)
      setNotice('Your session ended. Sign in again to continue.')
    })
    const timer = setTimeout(refresh, 0)
    return () => { clearTimeout(timer); requests.cancel(); unsubscribe() }
  }, [refresh, requests])

  const signIn = async event => {
    event.preventDefault()
    if (submitting) return
    if (session?.setup_required && password !== confirmation) {
      setError('The passwords do not match.'); return
    }
    setSubmitting(true)
    setError(null)
    setNotice(null)
    const result = await requests.run(signal => requestJson(session?.setup_required ? '/api/auth/setup' : '/api/auth/login', {
      ...jsonPost({ username: username.trim().toLowerCase(), password }), signal, publicAuth: true
    }))
    if (!result) return
    setSubmitting(false)
    if (result.error) {
      setPassword('')
      setConfirmation('')
      if (session?.setup_required && result.error.status === 409) {
        await refresh()
        setNotice('Initial setup is already complete. Sign in with an existing account.')
      } else setError(result.error.message)
      return
    }
    applySession(result.data)
  }

  const signOut = async () => {
    // Unmount protected data immediately, while retaining the in-memory CSRF
    // token until server-side session revocation is confirmed.
    setLogoutPending(true)
    setSubmitting(true)
    setError(null)
    requests.cancel()
    try {
      const next = await requestJson('/api/auth/logout', { method: 'POST' })
      applySession(next)
      setLogoutPending(false)
      setNotice('You have signed out.')
    } catch (failure) {
      if (failure.status === 401) {
        applySession({ ...session, authenticated: false, user: null, csrf_token: null })
        setLogoutPending(false)
      } else setError('Sign out could not be confirmed. Retry to revoke the server session.')
    } finally { setSubmitting(false) }
  }

  if (!loading && session?.authenticated && !logoutPending) {
    return children({ session, onLogout: signOut, onSessionChange: applySession })
  }
  const setup = session?.setup_required
  return <main className="auth-page">
    <section className="auth-card" aria-labelledby="auth-title">
      <div className="auth-brand"><BrainCircuit size={30} /><span>BlockMed <small>Research platform</small></span></div>
      <div className="auth-heading"><LockKeyhole size={22} /><h1 id="auth-title">{logoutPending ? 'Signing out' : loading ? 'Checking your session' : setup ? 'Create the local administrator' : 'Sign in to BlockMed'}</h1></div>
      {loading ? <p role="status">Connecting to the local authentication service…</p> : logoutPending ? <>
        <p>Research data has been cleared from this screen.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="btn btn-primary" onClick={signOut} disabled={submitting}>{submitting ? 'Revoking session…' : 'Retry sign out'}</button>
      </> : !session ? <>
        <p className="form-error" role="alert">{error || 'The authentication service is unavailable.'}</p>
        <button className="btn btn-primary" onClick={refresh}>Retry connection</button>
      </> : <>
        <p className="helper-text">{setup ? 'This is a one-time setup on this computer. Choose an administrator account to manage users and access the research workspace.' : 'Use a local account created by your administrator. Your role determines the available research actions.'}</p>
        {notice && <p className="save-notice" role="status">{notice}</p>}
        {error && <p className="form-error" role="alert">{error}</p>}
        <form onSubmit={signIn}>
          <fieldset disabled={submitting}>
            <label className="form-field">Username<input required minLength={3} maxLength={64} pattern="[a-z0-9][a-z0-9_.-]{2,63}" value={username} onChange={event => setUsername(event.target.value.toLowerCase())} autoComplete="username" autoCapitalize="none" spellCheck={false} /></label>
            <p className="field-hint">3–64 lowercase letters, digits, periods, underscores or hyphens.</p>
            <label className="form-field">Password
              <span style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                <input required type={showPassword ? 'text' : 'password'} minLength={setup ? 15 : 1} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} autoComplete={setup ? 'new-password' : 'current-password'} style={{ width: '100%', paddingRight: '2.5rem' }} />
                <button type="button" onClick={() => setShowPassword(v => !v)} aria-label={showPassword ? 'Hide password' : 'Show password'} style={{ position: 'absolute', right: '0.5rem', background: 'none', border: 'none', cursor: 'pointer', color: '#64748b', display: 'flex', padding: '0.25rem' }}>
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </span>
            </label>
            {setup && <><p className="field-hint">Choose a passphrase of 15–128 characters.</p><label className="form-field">Confirm password
              <span style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                <input required type={showConfirmation ? 'text' : 'password'} minLength={15} maxLength={128} value={confirmation} onChange={event => setConfirmation(event.target.value)} autoComplete="new-password" style={{ width: '100%', paddingRight: '2.5rem' }} />
                <button type="button" onClick={() => setShowConfirmation(v => !v)} aria-label={showConfirmation ? 'Hide confirm password' : 'Show confirm password'} style={{ position: 'absolute', right: '0.5rem', background: 'none', border: 'none', cursor: 'pointer', color: '#64748b', display: 'flex', padding: '0.25rem' }}>
                  {showConfirmation ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </span>
            </label></>}
          </fieldset>
          <button className="btn btn-primary auth-submit" type="submit" disabled={submitting}>{setup ? <UserPlus size={17} /> : <LogIn size={17} />}{submitting ? 'Please wait…' : setup ? 'Create administrator' : 'Sign in'}</button>
        </form>
      </>}
      <p className="auth-footnote">Local accounts protect access to this research workspace. Clinical validation and hospital identity federation are separate requirements.</p>
    </section>
  </main>
}
