import { useCallback, useEffect, useState } from 'react'
import { Users, UserPlus } from 'lucide-react'
import { createLatestRequest, jsonPost, requestJson } from '../api'

const roles = [
  ['viewer', 'Viewer — read the workspace'],
  ['researcher', 'Researcher — predictions, simulation and draft annotations'],
  ['reviewer', 'Reviewer — predictions and reference-label review'],
  ['admin', 'Administrator — accounts, exports and all research controls']
]

function AccountRow({ item, onSaved }) {
  const [role, setRole] = useState(item.role)
  const [active, setActive] = useState(Boolean(item.active))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      await requestJson(`/api/auth/users/${item.id}`, { ...jsonPost({ revision: item.revision, role, active }), method: 'PATCH' })
      await onSaved()
    } catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  return <tr><td>{item.username}{item.full_name ? <div className="helper-text" style={{ margin: 0 }}>{item.full_name}</div> : null}{error && <p role="alert" className="form-error">{error}</p>}</td>
    <td>{item.designation || '—'}</td>
    <td>{item.hospital_id || '—'}</td>
    <td><select aria-label={`Role for ${item.username}`} value={role} onChange={event => setRole(event.target.value)} disabled={busy}>{roles.map(([value]) => <option key={value} value={value}>{value}</option>)}</select></td>
    <td><label><input type="checkbox" checked={active} onChange={event => setActive(event.target.checked)} disabled={busy} /> Active account</label></td>
    <td><button className="btn" onClick={save} disabled={busy || (role === item.role && active === Boolean(item.active))}>{busy ? 'Saving…' : 'Save account changes'}</button></td></tr>
}

export default function UserAdmin({ currentUser }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('viewer')
  const [fullName, setFullName] = useState('')
  const [designation, setDesignation] = useState('')
  const [phone, setPhone] = useState('')
  const [hospitalId, setHospitalId] = useState('')
  const [requests] = useState(createLatestRequest)
  const load = useCallback(async () => {
    setLoading(true)
    const result = await requests.run(signal => requestJson('/api/auth/users', { signal }))
    if (!result) return
    setLoading(false)
    if (result.error) { setError(result.error.message); return }
    setItems(result.data.items || [])
  }, [requests])
  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => { clearTimeout(timer); requests.cancel() }
  }, [load, requests])
  const create = async event => {
    event.preventDefault()
    if (saving) return
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      await requestJson('/api/auth/users', jsonPost({
        username: username.trim().toLowerCase(),
        password,
        role,
        full_name: fullName.trim() || undefined,
        designation: designation.trim() || undefined,
        phone: phone.trim() || undefined,
        hospital_id: hospitalId.trim() || undefined,
      }))
      setNotice(`Account ${username.trim().toLowerCase()} created with the ${role} role.`)
      setUsername('')
      setPassword('')
      setRole('viewer')
      setFullName('')
      setDesignation('')
      setPhone('')
      setHospitalId('')
      await load()
    } catch (failure) { setError(failure.message); setPassword('') }
    finally { setSaving(false) }
  }
  return <section className="section-card">
    <div className="section-header"><div className="section-title"><Users size={18} /><span>Local account management</span></div><button className="btn" onClick={load} disabled={loading}>{loading ? 'Loading…' : 'Refresh accounts'}</button></div>
    <div className="panel-body">
      <p className="helper-text">Signed in as {currentUser.username}. Roles are enforced by the server. Accounts grant access to this local research platform and do not verify professional clinical credentials.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="save-notice" role="status">{notice}</p>}
      <form className="annotation-form" onSubmit={create}>
        <h3>Create account</h3>
        <fieldset disabled={saving}>
          <div className="form-grid">
            <label className="form-field">New username<input required minLength={3} maxLength={64} pattern="[a-z0-9][a-z0-9_.\-]{2,63}" value={username} onChange={event => setUsername(event.target.value.toLowerCase())} autoComplete="off" autoCapitalize="none" spellCheck={false} /></label>
            <label className="form-field">Initial password<input required type="password" minLength={15} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} autoComplete="new-password" /></label>
            <label className="form-field">Account role<select value={role} onChange={event => setRole(event.target.value)}>{roles.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label className="form-field">Full name (optional)<input maxLength={120} value={fullName} onChange={event => setFullName(event.target.value)} placeholder="e.g. Dr. Priya Kulkarni" /></label>
            <label className="form-field">Designation (optional)<input maxLength={120} value={designation} onChange={event => setDesignation(event.target.value)} placeholder="e.g. Consultant Radiologist" /></label>
            <label className="form-field">Contact phone (optional)<input type="tel" maxLength={40} value={phone} onChange={event => setPhone(event.target.value)} placeholder="e.g. +91 98765 43210" /></label>
            <label className="form-field">Hospital ID (optional)<input maxLength={64} value={hospitalId} onChange={event => setHospitalId(event.target.value)} placeholder="e.g. site-a" /></label>
          </div>
        </fieldset>
        <p className="helper-text">Use a unique passphrase of 15–128 characters. The password is never included in account lists.</p>
        <button className="btn btn-primary" type="submit" disabled={saving}><UserPlus size={16} />{saving ? 'Creating…' : 'Create account'}</button>
      </form>
      <p className="helper-text">Saving a role or active-status change revokes that account’s sessions. The last active administrator is protected.</p>
      <div className="table-scroll"><table className="google-table"><thead><tr><th>Username</th><th>Designation</th><th>Hospital</th><th>Role</th><th>Status</th><th>Action</th></tr></thead><tbody>
        {items.map(item => <AccountRow key={`${item.id}-${item.revision}`} item={item} onSaved={load} />)}
        {!items.length && <tr><td colSpan={6}>{loading ? 'Loading accounts…' : 'No accounts loaded.'}</td></tr>}
      </tbody></table></div>
    </div>
  </section>
}
