import { useState } from 'react'
import { jsonPost, requestJson } from '../api'

export default function AccountSecurity({ onSessionChange }) {
  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const submit = async event => {
    event.preventDefault()
    if (busy) return
    setError(null)
    setNotice(null)
    if (newPassword !== confirmation) { setError('The new passwords do not match.'); return }
    setBusy(true)
    try {
      const next = await requestJson('/api/auth/password', jsonPost({ old_password: oldPassword, new_password: newPassword }))
      onSessionChange(next)
      setNotice('Password changed. All previous sessions were revoked; this browser has a new session.')
    } catch (failure) { setError(failure.message) }
    finally { setOldPassword(''); setNewPassword(''); setConfirmation(''); setBusy(false) }
  }
  return <section className="section-card">
    <div className="section-header"><h2>Account security</h2></div>
    <div className="panel-body">
      <p className="helper-text">Choose a unique passphrase of 15–128 characters. Changing your password revokes every previous session.</p>
      {error && <p role="alert" className="form-error">{error}</p>}
      {notice && <p role="status" className="save-notice">{notice}</p>}
      <form onSubmit={submit}><fieldset disabled={busy}>
        <label className="form-field">Current password<input required type="password" minLength={15} maxLength={128} autoComplete="current-password" value={oldPassword} onChange={event => setOldPassword(event.target.value)} /></label>
        <label className="form-field">New password<input required type="password" minLength={15} maxLength={128} autoComplete="new-password" value={newPassword} onChange={event => setNewPassword(event.target.value)} /></label>
        <label className="form-field">Confirm new password<input required type="password" minLength={15} maxLength={128} autoComplete="new-password" value={confirmation} onChange={event => setConfirmation(event.target.value)} /></label>
      </fieldset><button className="btn btn-primary" disabled={busy}>{busy ? 'Changing password…' : 'Change password'}</button></form>
    </div>
  </section>
}
