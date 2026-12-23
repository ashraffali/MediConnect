import { useEffect, useMemo, useRef, useState } from 'react';
import { CircleMarker, MapContainer, Popup, TileLayer } from 'react-leaflet';
import {
  Activity, ArrowDownUp, ArrowLeft, ArrowRight, Bell, Building2, Check, CheckCheck,
  ChevronDown, Clock3, Cross, Download, Eye, EyeOff, Heart, LayoutDashboard, LogOut, MapPin,
  Minus, Package, Phone, Plus, Search, ShieldCheck, Siren, Truck, Users, X,
} from 'lucide-react';
import './platform.css';

const DEMO_ACCOUNTS = [
  { role: 'patient', email: 'patient@mediconnect.test', password: 'Patient!2026' },
  { role: 'pharmacy', email: 'citycare@mediconnect.test', password: 'Pharmacy!2026' },
  { role: 'admin', email: 'admin@mediconnect.test', password: 'MediConnect!2026' },
];

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    credentials: 'include',
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  });
  const type = response.headers.get('content-type') || '';
  const result = type.includes('application/json') ? await response.json() : null;
  if (!response.ok) throw new Error(result?.error || result?.detail || `Request failed (${response.status})`);
  return result;
}

function dateLabel(value) {
  if (!value) return 'Not recorded';
  return new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

function timeAgo(value) {
  if (!value) return 'Not updated';
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  if (minutes < 1) return 'Updated just now';
  if (minutes < 60) return `Updated ${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  return hours < 24 ? `Updated ${hours}h ago` : `Updated ${Math.floor(hours / 24)}d ago`;
}

function formatInr(value) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value) || 0);
}

function App() {
  const [data, setData] = useState(null);
  const socketRef = useRef(null);
  const activeMedicineIdRef = useRef(null);
  const [adminReport, setAdminReport] = useState(null);
  const [fraudReports, setFraudReports] = useState([]);
  const [page, setPage] = useState('search');
  const [authMode, setAuthMode] = useState('login');
  const [authRole, setAuthRole] = useState('patient');
  const [showPassword, setShowPassword] = useState(false);
  const [lampOn, setLampOn] = useState(true);
  const [authForm, setAuthForm] = useState({ name: '', email: '', password: '', pharmacyName: '', address: '', phone: '', license: '' });
  const [search, setSearch] = useState('');
  const [medicineCatalogSearch, setMedicineCatalogSearch] = useState('');
  const [strengthFilter, setStrengthFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [selectedMedicine, setSelectedMedicine] = useState(null);
  const [sortBy, setSortBy] = useState('distance');
  const [favoriteIds, setFavoriteIds] = useState([]);
  const [quantity, setQuantity] = useState(1);
  const [reservation, setReservation] = useState(null);
  const [inventoryForm, setInventoryForm] = useState({ medicineId: '', quantity: '', price: '', expiryDate: '' });
  const [transferForm, setTransferForm] = useState({ donorId: '', medicineId: '', quantity: '1' });
  const [profileForm, setProfileForm] = useState({ name: '', address: '', phone: '', lat: '', lng: '', hours: '' });
  const [issueForm, setIssueForm] = useState({ subject: '', category: 'availability', description: '' });
  const [fraudForm, setFraudForm] = useState({ itemType: 'url', value: '', description: '' });
  const [fraudResult, setFraudResult] = useState(null);
  const [chatLanguage, setChatLanguage] = useState('en');
  const [chatMessage, setChatMessage] = useState('');
  const [chatReply, setChatReply] = useState('');
  const [medicineForm, setMedicineForm] = useState({ id: '', name: '', genericName: '', strength: '', form: '', category: '' });
  const [showUnavailable, setShowUnavailable] = useState(false);
  const [scannerCode, setScannerCode] = useState('');
  const [scannerResult, setScannerResult] = useState(null);
  const [pinCode, setPinCode] = useState('');
  const [location, setLocation] = useState({ lat: 16.5062, lng: 80.6480, label: 'Vijayawada, Andhra Pradesh' });
  const [searchRadius, setSearchRadius] = useState(25);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function loadData(nextLocation = location) {
    const result = await request(`/api/data?lat=${nextLocation.lat}&lng=${nextLocation.lng}`);
    setData(result);
    if (result.user?.role === 'admin') {
      const report = await request('/api/admin/summary');
      setAdminReport(report);
    } else setAdminReport(null);
    return result;
  }

  useEffect(() => {
    loadData().catch((loadError) => setError(loadError.message));
  }, []);

  useEffect(() => {
    if (!data?.user) return undefined;
    let reconnectTimer;
    let pingTimer;
    let stopped = false;
    let reconnectDelay = 1000;
    let socket;
    const connect = () => {
      if (stopped) return;
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(`${protocol}//${window.location.host}/api/ws`);
      socket.onopen = () => {
        socketRef.current = socket;
        reconnectDelay = 1000;
        socket.send(JSON.stringify({ type: 'subscribe', medicineIds: activeMedicineIdRef.current ? [activeMedicineIdRef.current] : [] }));
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'ping' }));
        }, 20000);
      };
      socket.onmessage = (event) => {
        try {
          if (JSON.parse(event.data).type === 'data_changed') loadData().catch(() => {});
        } catch { setError('Received an unreadable live update.'); }
      };
      socket.onclose = () => {
        if (socketRef.current === socket) socketRef.current = null;
        window.clearInterval(pingTimer);
        if (!stopped) {
          reconnectTimer = window.setTimeout(connect, reconnectDelay);
          reconnectDelay = Math.min(reconnectDelay * 2, 30000);
        }
      };
      socket.onerror = () => socket.close();
    };
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(reconnectTimer);
      window.clearInterval(pingTimer);
      socket?.close();
    };
  }, [data?.user?.id]);

  const user = data?.user;
  const medicines = data?.medicines || [];
  const pharmacies = data?.pharmacies || [];
  const currentPharmacy = pharmacies.find((pharmacy) => pharmacy.id === user?.pharmacy_id);
  useEffect(() => {
    if (user?.role === 'admin' && page === 'fraud') {
      request('/api/admin/fraud-reports')
        .then((result) => setFraudReports(result.reports))
        .catch((loadError) => setError(loadError.message));
    }
  }, [page, user?.role]);
  useEffect(() => {
    if (currentPharmacy && !profileForm.name) {
      setProfileForm({
        name: currentPharmacy.name,
        address: currentPharmacy.address,
        phone: currentPharmacy.phone,
        lat: String(currentPharmacy.lat),
        lng: String(currentPharmacy.lng),
        hours: currentPharmacy.hours,
      });
    }
  }, [currentPharmacy, profileForm.name]);
  const query = search.trim().toLowerCase();
  const matchingMedicines = medicines.filter((medicine) => !query
    || [medicine.name, medicine.generic_name, medicine.strength, medicine.form, medicine.category, ...(medicine.aliases || [])]
      .some((value) => value?.toLowerCase().includes(query)))
    .filter((medicine) => !strengthFilter || medicine.strength === strengthFilter)
    .filter((medicine) => !categoryFilter || medicine.category === categoryFilter);
  const activeMedicine = selectedMedicine || matchingMedicines[0] || null;
  useEffect(() => {
    activeMedicineIdRef.current = activeMedicine?.id || null;
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type: 'subscribe', medicineIds: activeMedicineIdRef.current ? [activeMedicineIdRef.current] : [] }));
    }
  }, [activeMedicine?.id]);
  const pharmacyResults = useMemo(() => {
    if (!activeMedicine) return [];
    return pharmacies
      .map((pharmacy) => ({ pharmacy, stock: pharmacy.inventory.find((item) => item.medicine_id === activeMedicine.id) }))
      .filter(({ pharmacy }) => pharmacy.distance <= searchRadius)
      .filter(({ pharmacy, stock }) => pharmacy.verified && (showUnavailable || stock?.available > 0))
      .sort((a, b) => sortBy === 'price' ? (a.stock?.price ?? Infinity) - (b.stock?.price ?? Infinity) : a.pharmacy.distance - b.pharmacy.distance);
  }, [activeMedicine, pharmacies, showUnavailable, sortBy, searchRadius]);
  const mappedResults = pharmacyResults.filter(({ stock }) => stock?.available > 0);
  const alternatives = activeMedicine
    ? medicines.filter((medicine) => medicine.generic_name === activeMedicine.generic_name && medicine.id !== activeMedicine.id)
    : [];
  const notifications = data?.notifications || [];
  const unreadCount = notifications.filter((item) => !item.read).length;
  const catalogQuery = medicineCatalogSearch.trim().toLowerCase();
  const filteredCatalogMedicines = (adminReport?.medicines || []).filter((medicine) => !catalogQuery
    || [medicine.name, medicine.generic_name, medicine.strength, medicine.form, medicine.category, ...(medicine.aliases || [])]
      .some((value) => value?.toLowerCase().includes(catalogQuery)));

  async function refresh(nextLocation) {
    try { await loadData(nextLocation); }
    catch (refreshError) { setError(refreshError.message); }
  }

  async function act(callback, successMessage = '') {
    setError('');
    setBusy(true);
    try {
      await callback();
      if (successMessage) {
        setNotice(successMessage);
        window.setTimeout(() => setNotice(''), 3500);
      }
      await loadData();
    } catch (actionError) { setError(actionError.message); }
    finally { setBusy(false); }
  }

  function chooseDemo(account) {
    setAuthRole(account.role);
    setAuthForm((current) => ({ ...current, email: account.email, password: account.password }));
    setAuthMode('login');
  }

  async function submitAuth(event) {
    event.preventDefault();
    const endpoint = authMode === 'login' ? '/api/auth/login' : '/api/auth/register';
    const body = authMode === 'login' ? authForm : { ...authForm, role: authRole };
    await act(async () => {
      const result = await request(endpoint, { method: 'POST', body: JSON.stringify(body) });
      await loadData();
      setPage(result.user.role === 'patient' ? 'search' : result.user.role === 'pharmacy' ? 'dashboard' : 'overview');
    });
  }

  async function logout() {
    await act(async () => {
      await request('/api/auth/logout', { method: 'POST' });
      setSelectedMedicine(null);
      setPage('search');
    }, 'You have signed out.');
  }

  async function submitAvailabilityRequest(pharmacy) {
    if (!activeMedicine) return;
    await act(async () => {
      await request('/api/availability-requests', {
        method: 'POST',
        body: JSON.stringify({ pharmacyId: pharmacy.id, medicineId: activeMedicine.id }),
      });
    }, 'Availability request sent to the pharmacy.');
  }

  async function reserveMedicine() {
    if (!reservation || !activeMedicine) return;
    await act(async () => {
      await request('/api/reservations', {
        method: 'POST',
        body: JSON.stringify({ pharmacyId: reservation.id, medicineId: activeMedicine.id, quantity }),
      });
      setReservation(null);
      setPage('reservations');
    }, 'Request sent. The pharmacy will confirm your reservation.');
  }

  async function saveInventory(event) {
    event.preventDefault();
    await act(async () => {
      await request('/api/inventory', { method: 'PUT', body: JSON.stringify({ ...inventoryForm, quantity: Number(inventoryForm.quantity), price: Number(inventoryForm.price) }) });
      setInventoryForm({ medicineId: '', quantity: '', price: '', expiryDate: '' });
    }, 'Inventory updated and availability shared.');
  }

  async function savePharmacyProfile(event) {
    event.preventDefault();
    await act(() => request('/api/pharmacy/profile', {
      method: 'PUT',
      body: JSON.stringify({ ...profileForm, lat: Number(profileForm.lat), lng: Number(profileForm.lng) }),
    }), 'Pharmacy profile updated.');
  }

  async function updateReservationStatus(id, status) {
    await act(() => request(`/api/reservations/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }), `Reservation ${status}.`);
  }

  async function updateAvailabilityRequestStatus(id, status) {
    await act(() => request(`/api/availability-requests/${id}/status?status=${status}`, { method: 'PATCH' }), `Availability request marked ${status}.`);
  }

  async function submitTransfer(event) {
    event.preventDefault();
    await act(async () => {
      await request('/api/transfers', { method: 'POST', body: JSON.stringify({ ...transferForm, quantity: Number(transferForm.quantity) }) });
      setTransferForm({ donorId: '', medicineId: '', quantity: '1' });
    }, 'Stock transfer request sent.');
  }

  async function updateTransferStatus(id, status) {
    await act(() => request(`/api/transfers/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }), `Transfer ${status}.`);
  }

  async function togglePharmacyVerification(pharmacy, verified) {
    await act(() => request(`/api/admin/pharmacies/${pharmacy.id}/verify`, { method: 'PATCH', body: JSON.stringify({ verified }) }), `${pharmacy.name} ${verified ? 'verified' : 'set to pending'}.`);
  }

  async function togglePatientStatus(patient, active) {
    await act(() => request(`/api/admin/patients/${patient.id}/status`, { method: 'PATCH', body: JSON.stringify({ active }) }), `${patient.name}'s account ${active ? 'activated' : 'deactivated'}.`);
  }

  async function updateFraudReportStatus(id, status) {
    await act(
      () => request(`/api/admin/fraud-reports/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }),
      `Fraud report marked ${status}.`,
    );
    const result = await request('/api/admin/fraud-reports');
    setFraudReports(result.reports);
  }

  async function verifyFraudItem(event) {
    event.preventDefault();
    try {
      setError('');
      const result = await request('/api/fraud/verify', {
        method: 'POST',
        body: JSON.stringify({
          item_type: fraudForm.itemType,
          value: fraudForm.value,
          description: fraudForm.description,
        }),
      });
      setFraudResult(result);
    } catch (verificationError) {
      setError(verificationError.message);
    }
  }

  async function submitFraudReport(event) {
    event.preventDefault();
    await act(async () => {
      await request('/api/fraud/reports', {
        method: 'POST',
        body: JSON.stringify({
          item_type: fraudForm.itemType,
          value: fraudForm.value,
          description: fraudForm.description,
        }),
      });
      setFraudForm({ itemType: 'url', value: '', description: '' });
      setFraudResult(null);
    }, 'Fraud report submitted for moderator review.');
  }

  async function sendChatMessage(event) {
    event.preventDefault();
    if (!chatMessage.trim()) return;
    try {
      setError('');
      const result = await request('/api/chatbot', {
        method: 'POST',
        body: JSON.stringify({ message: chatMessage, language: chatLanguage }),
      });
      setChatReply(result.reply);
    } catch (chatError) {
      setError(chatError.message);
    }
  }

  async function submitIssue(event) {
    event.preventDefault();
    await act(async () => {
      await request('/api/issues', { method: 'POST', body: JSON.stringify(issueForm) });
      setIssueForm({ subject: '', category: 'availability', description: '' });
    }, 'Issue report sent to the MediConnect team.');
  }

  async function updateIssueStatus(issueId, status) {
    await act(() => request(`/api/admin/issues/${issueId}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }), 'Issue status updated.');
  }

  async function submitMedicine(event) {
    event.preventDefault();
    await act(async () => {
      await request('/api/admin/medicines', { method: 'POST', body: JSON.stringify(medicineForm) });
      setMedicineForm({ id: '', name: '', genericName: '', strength: '', form: '', category: '' });
    }, 'Medicine added to the catalog.');
  }

  async function markNotificationsRead() {
    await act(() => request('/api/notifications/read', { method: 'PATCH' }), 'Notifications marked as read.');
  }

  function lookupScannerCode(event) {
    event?.preventDefault();
    const code = scannerCode.trim().toLowerCase();
    if (!code) return;
    const match = medicines.find((medicine) =>
      medicine.id.toLowerCase() === code
      || medicine.name.toLowerCase().includes(code)
      || medicine.generic_name.toLowerCase().includes(code),
    );
    setScannerResult(match || null);
    if (match) {
      setSelectedMedicine(match);
      setSearch(match.name);
    }
  }

  function useMyLocation() {
    if (!navigator.geolocation) { setError('Location services are not available in this browser.'); return; }
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      const next = { lat: coords.latitude, lng: coords.longitude, label: 'Near me' };
      setLocation(next);
      loadData(next).catch((loadError) => setError(loadError.message));
    }, () => setError('Location permission was not granted. Showing sample locations instead.'));
  }

  const nav = user?.role === 'admin'
    ? [{ id: 'overview', label: 'Dashboard', icon: LayoutDashboard }, { id: 'pharmacies', label: 'Pharmacies', icon: Building2 }, { id: 'patients', label: 'Patients', icon: Users }, { id: 'medicines', label: 'Medicine listings', icon: Cross }, { id: 'activity', label: 'Inventory activity', icon: Activity }, { id: 'reservations', label: 'Reservations', icon: Package }, { id: 'fraud', label: 'Fraud reports', icon: ShieldCheck }, { id: 'issues', label: 'Reported issues', icon: Siren }]
    : user?.role === 'pharmacy'
      ? [{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { id: 'inventory', label: 'Inventory', icon: Package }, { id: 'requests', label: 'Medicine requests', icon: Check }, { id: 'transfers', label: 'Stock transfers', icon: Truck }, { id: 'profile', label: 'Pharmacy profile', icon: Building2 }, { id: 'notifications', label: 'Notifications', icon: Bell }, { id: 'issues', label: 'Report an issue', icon: Siren }]
      : [{ id: 'search', label: 'Find medicines', icon: Search }, { id: 'scanner', label: 'Barcode / QR scan', icon: Cross }, { id: 'nearby', label: 'Nearby pharmacies', icon: MapPin }, { id: 'reservations', label: 'My requests', icon: Check }, { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { id: 'notifications', label: 'Notifications', icon: Bell }, { id: 'issues', label: 'Report an issue', icon: Siren }];

  if (!data) return <div className="platform-loading"><div className="brand-mark"><Cross size={19} /></div><p>{error || 'Connecting to the medicine network...'}</p><span>Start both services with <code>npm run dev</code>.</span></div>;

  if (!user) {
    return (
      <div className={`auth-screen${lampOn ? '' : ' lamp-off'}`}>
        <button className="auth-theme-button" type="button" aria-label="Toggle lamp" onClick={() => setLampOn((current) => !current)}><span /></button>
        <div className="auth-layout">
          <section className="auth-art" aria-label="MediConnect">
            <div className="auth-plate" aria-hidden="true"><div className="auth-plate-inner" /></div>
            <div className="auth-cone" aria-hidden="true" />
            <svg className="auth-lamp" viewBox="0 0 240 364" role="img" aria-label="Desk lamp">
              <path d="M52 49H188C188 49 168 75 120 75C72 75 52 49 52 49Z" fill="#3a4f62" />
              <rect x="48" y="46" width="144" height="12" rx="6" fill="#4a6174" />
              <ellipse cx="120" cy="46" rx="72" ry="24" fill="#5a6f7d" />
              <ellipse cx="120" cy="50" rx="58" ry="16" fill="#6d5d50" />
              <circle cx="120" cy="49" rx="8" fill="#f7ca72" />
              <rect x="112" y="57" width="16" height="118" rx="8" fill="#6d7d88" />
              <circle cx="120" cy="177" r="18" fill="#bdc7cc" />
              <path d="M120 177L166 255" stroke="#6d7d88" strokeWidth="16" strokeLinecap="round" />
              <circle cx="166" cy="255" r="17" fill="#bdc7cc" />
              <path d="M166 255L78 318" stroke="#6d7d88" strokeWidth="16" strokeLinecap="round" />
              <ellipse cx="78" cy="320" rx="68" ry="20" fill="#37485a" />
            </svg>
          </section>
          <main className="auth-card">
            <div className="auth-tabs"><button type="button" className={authMode === 'login' ? 'selected' : ''} onClick={() => setAuthMode('login')}>Sign In</button><button type="button" className={authMode === 'register' ? 'selected' : ''} onClick={() => setAuthMode('register')}>Create Account</button></div>
            {authMode === 'register' && <div className="role-switch"><button type="button" className={authRole === 'patient' ? 'selected' : ''} onClick={() => setAuthRole('patient')}>Patient</button><button type="button" className={authRole === 'pharmacy' ? 'selected' : ''} onClick={() => setAuthRole('pharmacy')}>Pharmacy</button></div>}
            <h1 id="title">{authMode === 'login' ? 'Welcome back!' : authRole === 'pharmacy' ? 'Register your pharmacy.' : 'Join MediConnect.'}</h1>
            <p className="auth-subtitle">{authMode === 'login' ? 'Enter your credentials to enter the studio.' : 'Register your studio access credentials.'}</p>
            <form className="auth-form" onSubmit={submitAuth}>
              {authMode === 'register' && <label>{authRole === 'pharmacy' ? 'Manager name' : 'Full name'}<input required value={authForm.name} onChange={(event) => setAuthForm({ ...authForm, name: event.target.value })} placeholder="Elena Vance" /></label>}
              {authMode === 'register' && authRole === 'pharmacy' && <><label>Pharmacy name<input required value={authForm.pharmacyName} onChange={(event) => setAuthForm({ ...authForm, pharmacyName: event.target.value })} placeholder="Community Pharmacy" /></label><label>Indian address<input required value={authForm.address} onChange={(event) => setAuthForm({ ...authForm, address: event.target.value })} placeholder="Area, city, state, PIN code" /></label><div className="auth-two"><label>Contact phone (+91)<input required value={authForm.phone} onChange={(event) => setAuthForm({ ...authForm, phone: event.target.value })} placeholder="+91 98765 43210" /></label><label>License / registration<input required value={authForm.license} onChange={(event) => setAuthForm({ ...authForm, license: event.target.value })} placeholder="License number" /></label></div></>}
              <label>Email address<input type="email" required autoComplete="email" value={authForm.email} onChange={(event) => setAuthForm({ ...authForm, email: event.target.value })} placeholder="architect@codecraft.studio" /></label>
              <label>Password
                <div className="password-box">
                  <input type={showPassword ? 'text' : 'password'} required minLength="8" autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} value={authForm.password} onChange={(event) => setAuthForm({ ...authForm, password: event.target.value })} placeholder="Enter password" />
                  <button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword((current) => !current)}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button>
                </div>
              </label>
              {error && <p className="form-error">{error}</p>}
              <button className="primary-button auth-submit" disabled={busy}>{busy ? 'Please wait...' : authMode === 'login' ? 'Sign in' : 'Create account'} <ArrowRight size={16} /></button>
            </form>
            <div className="demo-login"><span>DEMO ACCOUNTS</span><div>{DEMO_ACCOUNTS.map((account) => <button key={account.role} onClick={() => chooseDemo(account)}>{account.role}</button>)}</div></div>
          </main>
        </div>
      </div>
    );
  }

  const pageTitle = nav.find((item) => item.id === page)?.label || 'Your workspace';
  const pharmacyInventory = data.inventory || [];
  const pendingReservations = (data.reservations || []).filter((item) => item.status === 'pending');
  const pendingTransfers = (data.transfers || []).filter((item) => item.status === 'pending');
  const expiringInventory = pharmacyInventory.filter((item) => {
    const days = (new Date(`${item.expiry_date}T00:00:00`) - new Date()) / 86400000;
    return days >= 0 && days <= 60;
  });

  return (
    <div className="platform-shell">
      <aside className="platform-sidebar">
        <button className="platform-brand" onClick={() => setPage(user.role === 'patient' ? 'search' : user.role === 'pharmacy' ? 'dashboard' : 'overview')}><span className="brand-mark"><Cross size={18} strokeWidth={3} /></span><span>medi<span>connect</span></span></button>
        <div className="workspace-label">{user.role === 'admin' ? 'PLATFORM ADMIN' : user.role === 'pharmacy' ? 'PHARMACY WORKSPACE' : 'PATIENT WORKSPACE'}</div>
        <nav className="platform-nav">{nav.map(({ id, label, icon: Icon }) => <button key={id} className={page === id ? 'active' : ''} onClick={() => setPage(id)}><Icon size={17} /><span>{label}</span>{id === 'notifications' && unreadCount > 0 && <b>{unreadCount}</b>}{id === 'requests' && pendingReservations.length > 0 && <b>{pendingReservations.length}</b>}</button>)}</nav>
        <div className="sidebar-promo"><div className="sidebar-promo-icon"><ShieldCheck size={17} /></div><strong>Stock with a timestamp.</strong><p>Every availability result shows when a pharmacy last updated its inventory.</p></div>
        <div className="account-control"><div className="account-avatar">{user.name.split(' ').map((part) => part[0]).slice(0, 2).join('').toUpperCase()}</div><div className="account-copy"><strong>{user.name}</strong><span>{user.role === 'admin' ? 'Administrator' : user.role === 'pharmacy' ? currentPharmacy?.name || 'Pharmacy account' : user.email}</span></div><button onClick={logout} aria-label="Sign out" title="Sign out"><LogOut size={16} /></button></div>
      </aside>

      <main className="platform-main">
        <header className="platform-topbar"><div><span className="platform-breadcrumb">WORKSPACE</span><ArrowRight size={13} /><strong>{pageTitle}</strong></div><div className="topbar-actions"><button className="location-button" onClick={user.role === 'patient' ? useMyLocation : undefined}><MapPin size={15} />{user.role === 'patient' ? location.label : user.role === 'pharmacy' ? currentPharmacy?.address || 'Registration pending' : 'System overview'}{user.role === 'patient' && <ChevronDown size={14} />}</button><button className="notification-bell" aria-label="Open notifications" onClick={() => setPage('notifications')}><Bell size={17} />{unreadCount > 0 && <i>{unreadCount}</i>}</button><span className="topbar-role">{user.role.toUpperCase()}</span></div></header>
        <div className="platform-content">
          {error && <div className="platform-error"><Siren size={16} />{error}<button onClick={() => setError('')} aria-label="Dismiss"><X size={15} /></button></div>}

          {user.role === 'patient' && page === 'search' && (
            <>
              <div className="page-heading patient-heading"><div><p className="platform-kicker">YOUR LOCAL PHARMACY FINDER</p><h1>Find your medicine.<br /><em>Keep your day moving.</em></h1><p>Compare available stock, prices and distance before you leave home.</p></div><div className="heading-mark"><span>{mappedResults.length.toString().padStart(2, '0')}</span><small>pharmacies<br />with stock</small></div></div>
              <section className="finder-search"><Search size={20} /><input value={search} onChange={(event) => { setSearch(event.target.value); setSelectedMedicine(null); }} placeholder="Medicine or generic name (e.g. ibuprofen)" aria-label="Search medicines" /><kbd>MEDICINE</kbd><button className="primary-button" onClick={() => setSelectedMedicine(matchingMedicines[0] || null)}>Find stock <ArrowRight size={15} /></button></section>
              <div className="india-location-tools">
                <label>Location
                  <select value={location.label} onChange={(event) => {
                    const cities = {
                      'Vijayawada, Andhra Pradesh': { lat: 16.5062, lng: 80.6480 },
                      'Guntur, Andhra Pradesh': { lat: 16.3067, lng: 80.4365 },
                      'Ponnur, Andhra Pradesh': { lat: 16.0588, lng: 80.5504 },
                      'Tenali, Andhra Pradesh': { lat: 16.2424, lng: 80.6450 },
                      'Mangalagiri, Andhra Pradesh': { lat: 16.4307, lng: 80.5683 },
                      'Amaravati, Andhra Pradesh': { lat: 16.5417, lng: 80.5150 },
                      'Hyderabad, Telangana': { lat: 17.3850, lng: 78.4867 },
                      'Visakhapatnam, Andhra Pradesh': { lat: 17.6868, lng: 83.2185 },
                      'Chennai, Tamil Nadu': { lat: 13.0827, lng: 80.2707 },
                      'Bengaluru, Karnataka': { lat: 12.9716, lng: 77.5946 },
                    };
                    const next = { ...cities[event.target.value], label: event.target.value };
                    setLocation(next);
                    loadData(next).catch((loadError) => setError(loadError.message));
                  }}>
                    {['Vijayawada, Andhra Pradesh','Guntur, Andhra Pradesh','Ponnur, Andhra Pradesh','Tenali, Andhra Pradesh','Mangalagiri, Andhra Pradesh','Amaravati, Andhra Pradesh','Hyderabad, Telangana','Visakhapatnam, Andhra Pradesh','Chennai, Tamil Nadu','Bengaluru, Karnataka'].map((city) => <option key={city} value={city}>{city}</option>)}
                  </select>
                </label>
                <label>Search radius
                  <select value={searchRadius} onChange={(event) => setSearchRadius(Number(event.target.value))}>
                    {[1, 5, 10, 25].map((radius) => <option key={radius} value={radius}>{radius} km</option>)}
                  </select>
                </label>
              </div>
              <div className="medicine-filters">
                <label>Strength
                  <select value={strengthFilter} onChange={(event) => setStrengthFilter(event.target.value)}>
                    <option value="">All strengths</option>
                    {[...new Set(medicines.map((medicine) => medicine.strength).filter(Boolean))].sort().map((strength) => <option key={strength} value={strength}>{strength}</option>)}
                  </select>
                </label>
                <label>Category
                  <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}>
                    <option value="">All categories</option>
                    {[...new Set(medicines.map((medicine) => medicine.category).filter(Boolean))].sort().map((category) => <option key={category} value={category}>{category}</option>)}
                  </select>
                </label>
                {(strengthFilter || categoryFilter) && <button type="button" onClick={() => { setStrengthFilter(''); setCategoryFilter(''); }}>Clear filters</button>}
              </div>
              <div className="search-hints"><span>TRY</span>{medicines.filter((medicine) => medicine.id === medicine.generic_name).slice(0, 4).map((medicine) => <button key={medicine.id} onClick={() => { setSearch(medicine.generic_name); setSelectedMedicine(medicine); }}>{medicine.name}</button>)}</div>
              <section className="patient-result-heading"><div><div className="section-label"><span className="pulse-dot" /> PHARMACY AVAILABILITY</div><h2>{activeMedicine ? `${activeMedicine.name} ${activeMedicine.strength}` : 'Search medicines'}<span>{activeMedicine?.generic_name ? ` · generic: ${activeMedicine.generic_name}` : ''}</span></h2></div><div className="result-tools"><span>{pharmacyResults.length} pharmacies</span><label className="availability-toggle"><input type="checkbox" checked={showUnavailable} onChange={(event) => setShowUnavailable(event.target.checked)} /><span>Show unavailable</span></label><label><ArrowDownUp size={14} /><select value={sortBy} onChange={(event) => setSortBy(event.target.value)} aria-label="Sort pharmacy results"><option value="distance">Nearest first</option><option value="price">Lowest price</option></select><ChevronDown size={13} /></label></div></section>
              {alternatives.length > 0 && <div className="alternative-note"><span className="alternative-icon"><Cross size={14} /></span><div><strong>Related brand listing</strong><span>{alternatives.map((item) => item.name).join(', ')} share the generic name {activeMedicine.generic_name}. Ask a pharmacist to review suitability; this is not a substitution recommendation.</span></div></div>}
              <div className="patient-results-grid"><div className="result-list">
                {pharmacyResults.map(({ pharmacy, stock }, index) => <article className="result-card" key={pharmacy.id}>
                  <div className="result-card-top"><span className={`result-index ${index === 0 ? 'best' : ''}`}>0{index + 1}</span><span className="distance-value"><NavigationIcon />{pharmacy.distance.toFixed(1)} km away</span><button className={`save-pharmacy ${favoriteIds.includes(pharmacy.id) ? 'saved' : ''}`} onClick={() => setFavoriteIds((ids) => ids.includes(pharmacy.id) ? ids.filter((id) => id !== pharmacy.id) : [...ids, pharmacy.id])} aria-label="Save pharmacy"><Heart size={17} fill={favoriteIds.includes(pharmacy.id) ? 'currentColor' : 'none'} /></button></div>
                  <div className="result-pharmacy-name"><h3>{pharmacy.name}</h3><span className="verified-tag"><ShieldCheck size={12} /> VERIFIED</span></div><p className="result-address"><MapPin size={13} />{pharmacy.address}</p>
                  <div className={`availability-row ${stock?.available ? '' : 'unavailable-row'}`}><span className="availability-pill"><i />{stock?.available > 5 ? 'IN STOCK' : stock?.available > 0 ? 'LIMITED STOCK' : 'UNAVAILABLE'}</span><strong>{stock?.available || 0} <small>available</small></strong></div>
                  <div className="result-meta-row"><span className="result-price">{stock ? formatInr(stock.price) : 'Ask pharmacy'}{stock && <small> / pack</small>}</span><span className="freshness"><Clock3 size={12} />{timeAgo(stock?.updated_at || pharmacy.updated_at)}</span></div>
                  <div className="result-actions"><button className="primary-button" disabled={busy || (!stock?.available && stock)} onClick={() => stock?.available ? (setReservation(pharmacy), setQuantity(1)) : submitAvailabilityRequest(pharmacy)}>{stock?.available ? 'Request reservation' : 'Request availability'} <ArrowRight size={14} /></button><a href={`tel:${pharmacy.phone}`} aria-label={`Call ${pharmacy.name}`}><Phone size={15} /><span>Call</span></a></div>
                </article>)}
                {pharmacyResults.length === 0 && <div className="empty-panel"><div><Search size={21} /></div><h3>{activeMedicine ? 'No nearby stock found' : query ? 'Medicine not in catalog' : 'Start with a medicine name'}</h3><p>{activeMedicine ? 'No verified pharmacy currently reports this medicine available in your area.' : query ? `No catalog entry matches "${search}". Ask an administrator to add it.` : 'Search by brand or generic name to compare pharmacy availability.'}</p></div>}
              </div>
              <aside className="patient-map-panel">
                <div className="map-title"><div><span>PHARMACY LOCATIONS</span><h3>Near {location.label}</h3></div><button onClick={useMyLocation} title="Use my location"><MapPin size={15} /></button></div>
                <div className="patient-map">{mappedResults.length ? <MapContainer center={[location.lat, location.lng]} zoom={13} scrollWheelZoom={false} zoomControl={false}><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{mappedResults.map(({ pharmacy, stock }, index) => <CircleMarker key={pharmacy.id} center={[pharmacy.lat, pharmacy.lng]} radius={9} pathOptions={{ color: '#fff', weight: 3, fillColor: index === 0 ? '#df704f' : '#225c49', fillOpacity: 1 }}><Popup><strong>{pharmacy.name}</strong><br />{stock.available} in stock · {formatInr(stock.price)}<br />{pharmacy.phone}</Popup></CircleMarker>)}</MapContainer> : <div className="map-no-results"><MapPin size={21} /><span>No available locations to map</span></div>}</div>
                <div className="map-bottom"><span><span className="map-key-dot" /> {mappedResults.length} locations with stock</span><span>OpenStreetMap</span></div>
              </aside>
            </div>
              <p className="data-caveat"><ShieldCheck size={14} /> Availability last updated at each pharmacy. Call to confirm stock before traveling.</p>
            </>
          )}

          {user.role === 'patient' && page === 'scanner' && (
            <section className="workspace-page scanner-page">
              <div className="page-heading compact">
                <div><p className="platform-kicker">MEDICINE IDENTIFIER</p><h1>Barcode / QR scan<em>.</em></h1><p>Enter or scan a medicine code to check details and nearby batches.</p></div>
              </div>
              <div className="scanner-grid">
                <form className="scanner-panel" onSubmit={lookupScannerCode}>
                  <div className="scanner-viewport"><Cross size={38} strokeWidth={1.5} /><span>Ready to scan</span><small>Use a supported camera or enter a code below</small></div>
                  <label>Barcode, QR value or medicine name
                    <div className="scanner-input"><Search size={16} /><input value={scannerCode} onChange={(event) => setScannerCode(event.target.value)} placeholder="Try ibuprofen or amoxicillin" /><button className="primary-button">Look up</button></div>
                  </label>
                </form>
                <aside className="scanner-result">
                  {scannerResult ? <>
                    <div className="verified-tag"><ShieldCheck size={12} /> CATALOG MATCH</div>
                    <h2>{scannerResult.name} {scannerResult.strength}</h2>
                    <p>{scannerResult.generic_name} · {scannerResult.form}</p>
                    <dl><div><dt>Category</dt><dd>{scannerResult.category}</dd></div><div><dt>Strength</dt><dd>{scannerResult.strength}</dd></div><div><dt>Stock locations</dt><dd>{pharmacies.filter((pharmacy) => pharmacy.inventory?.some((item) => item.medicine_id === scannerResult.id && item.available > 0)).length}</dd></div></dl>
                    <button className="primary-button" onClick={() => setPage('search')}>View pharmacy availability <ArrowRight size={15} /></button>
                  </> : <div className="scanner-empty"><Package size={28} /><h3>{scannerCode ? 'No matching medicine found' : 'No code entered yet'}</h3><p>{scannerCode ? 'Check the barcode or try the medicine name.' : 'Enter a printed code or medicine name to begin.'}</p></div>}
                </aside>
              </div>
            </section>
          )}

          {user.role === 'patient' && page === 'nearby' && (
            <section className="workspace-page nearby-page">
              <div className="page-heading compact"><div><p className="platform-kicker">INDIA PHARMACY LOCATOR</p><h1>Nearby pharmacies<em>.</em></h1><p>Search by Indian PIN code and compare opening hours and distance.</p></div></div>
              <form className="pin-search" onSubmit={(event) => { event.preventDefault(); if (/^\d{6}$/.test(pinCode)) setNotice(`Showing nearby pharmacies for PIN ${pinCode}.`); else setError('Enter a valid 6-digit Indian PIN code.'); }}>
                <MapPin size={18} /><input inputMode="numeric" pattern="[0-9]{6}" maxLength="6" value={pinCode} onChange={(event) => setPinCode(event.target.value.replace(/\D/g, ''))} placeholder="Enter 6-digit PIN code" aria-label="Indian PIN code" /><button className="primary-button">Find nearby <ArrowRight size={15} /></button>
              </form>
              <div className="nearby-grid">
                <div className="nearby-list">{pharmacies.filter((pharmacy) => pharmacy.verified).sort((a, b) => a.distance - b.distance).map((pharmacy) => <article className="nearby-card" key={pharmacy.id}><div><span className="verified-tag"><ShieldCheck size={11} /> VERIFIED</span><h3>{pharmacy.name}</h3><p><MapPin size={13} /> {pharmacy.address}</p></div><dl><div><dt>Distance</dt><dd>{pharmacy.distance.toFixed(1)} km</dd></div><div><dt>Hours</dt><dd>{pharmacy.hours}</dd></div></dl><a className="outline-button" href={`https://www.google.com/maps/dir/?api=1&destination=${pharmacy.lat},${pharmacy.lng}`} target="_blank" rel="noreferrer">Get directions <ArrowRight size={13} /></a></article>)}</div>
                <aside className="nearby-map"><div className="map-title"><div><span>LOCATION MAP</span><h3>{pinCode ? `PIN ${pinCode}` : location.label}</h3></div><button onClick={useMyLocation}><MapPin size={15} /></button></div>{mappedResults.length ? <MapContainer center={[location.lat, location.lng]} zoom={12} scrollWheelZoom={false}><TileLayer attribution='&copy; OpenStreetMap' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{mappedResults.map(({ pharmacy, stock }) => <CircleMarker key={pharmacy.id} center={[pharmacy.lat, pharmacy.lng]} radius={8} pathOptions={{ color: '#fff', weight: 3, fillColor: '#225c49', fillOpacity: 1 }}><Popup><strong>{pharmacy.name}</strong><br />{stock.available} in stock · {formatInr(stock.price)}<br />{pharmacy.hours}<br />{pharmacy.phone}</Popup></CircleMarker>)}</MapContainer> : <div className="map-no-results"><MapPin size={21} /><span>{activeMedicine ? 'No pharmacies report this medicine in stock' : 'Search for a medicine to map available pharmacies'}</span></div>}</aside>
              </div>
            </section>
          )}

          {user.role === 'patient' && page === 'dashboard' && (
            <section className="workspace-page">
              <div className="page-heading compact"><div><p className="platform-kicker">MY MEDICINE NETWORK</p><h1>Dashboard<em>.</em></h1><p>A quick overview of requests, stock alerts and saved pharmacies.</p></div></div>
              <div className="metric-grid">
                {[
                  ['Active requests', data.reservations.filter((item) => item.status === 'pending').length, 'Awaiting pharmacy decision', Package],
                  ['Pharmacies nearby', pharmacies.filter((pharmacy) => pharmacy.verified && pharmacy.distance <= searchRadius).length, `Within ${searchRadius} km`, Building2],
                  ['Saved pharmacies', favoriteIds.length, 'From recent searches', Heart],
                  ['Unread notifications', unreadCount, 'Account and stock updates', Bell],
                ].map(([label, count, sub, Icon]) => <article className="metric-card" key={label}><div><span>{label}</span><Icon size={17} /></div><strong>{count}</strong><small>{sub}</small></article>)}
              </div>
              <div className="admin-overview-grid">
                <section className="report-panel"><div className="report-heading"><div><span>RECENT REQUESTS</span><h3>Medicine requests</h3></div><button onClick={() => setPage('reservations')}>View all <ArrowRight size={14} /></button></div>{data.reservations.slice(0, 5).map((item) => <div className="review-row" key={item.id}><span className="review-initial"><Package size={13} /></span><div><strong>{item.medicine_name}</strong><small>{item.pharmacy_name} · {item.quantity} pack{item.quantity === 1 ? '' : 's'}</small></div><span className={`status-tag ${item.status}`}>{item.status}</span></div>)}{data.reservations.length === 0 && <div className="small-empty">No medicine requests submitted yet.</div>}</section>
                <section className="report-panel"><div className="report-heading"><div><span>NETWORK STATUS</span><h3>Stock and expiry alerts</h3></div><Siren size={17} /></div>{notifications.slice(0, 5).map((item) => <div className="review-row" key={item.id}><span className="review-initial"><Bell size={13} /></span><div><strong>{item.title}</strong><small>{item.message}</small></div>{!item.read && <i className="unread-dot" />}</div>)}{notifications.length === 0 && <div className="small-empty">No stock or expiry alerts right now.</div>}</section>
              </div>
            </section>
          )}

          {user.role === 'patient' && page === 'reservations' && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">YOUR MEDICINE, HELD</p><h1>My reservations<em>.</em></h1><p>Track pharmacy decisions and pickup details.</p></div></div><div className="table-wrap"><table><thead><tr><th>MEDICINE</th><th>PHARMACY</th><th>QUANTITY</th><th>REQUESTED</th><th>STATUS</th></tr></thead><tbody>{data.reservations.map((item) => <tr key={item.id}><td><strong>{item.medicine_name} {item.strength}</strong><small>Generic: {item.generic_name}</small></td><td>{item.pharmacy_name}<small>{item.pharmacy_address}</small></td><td>{item.quantity} pack{item.quantity === 1 ? '' : 's'}</td><td>{new Date(item.created_at).toLocaleString()}</td><td><span className={`status-tag ${item.status}`}>{item.status}</span></td></tr>)}</tbody></table>{data.reservations.length === 0 && <div className="table-empty">No reservations yet. Find a medicine and send a request to a pharmacy.</div>}</div></section>}

          {user.role === 'patient' && page === 'notifications' && <NotificationPage notifications={notifications} onMarkRead={markNotificationsRead} />}

          {page === 'fraud' && user.role === 'patient' && <section className="workspace-page fraud-page">
            <div className="page-heading compact"><div><p className="platform-kicker">DIGITAL SAFETY</p><h1>Fraud checker<em>.</em></h1><p>Check suspicious links, phone numbers and payment requests.</p></div></div>
            <div className="fraud-grid">
              <form className="issue-form" onSubmit={verifyFraudItem}>
                <label>Item type<select value={fraudForm.itemType} onChange={(event) => setFraudForm({ ...fraudForm, itemType: event.target.value })}><option value="url">Suspicious URL</option><option value="phone">Phone number</option><option value="payment_request">Payment request / UPI</option></select></label>
                <label>{fraudForm.itemType === 'url' ? 'URL' : fraudForm.itemType === 'phone' ? 'Phone number' : 'Payment request'}<input required value={fraudForm.value} onChange={(event) => setFraudForm({ ...fraudForm, value: event.target.value })} placeholder={fraudForm.itemType === 'phone' ? '+91 98765 43210' : 'Example: https://example.com or secure@upi'} /></label>
                <label>Details<textarea rows="3" value={fraudForm.description} onChange={(event) => setFraudForm({ ...fraudForm, description: event.target.value })} placeholder="Describe what happened or what looks suspicious." /></label>
                <button className="primary-button" type="submit" disabled={busy}>Check risk <ShieldCheck size={15} /></button>
                {fraudForm.value && <button className="outline-button" type="button" onClick={submitFraudReport} disabled={busy}>Report to community</button>}
              </form>
              <aside className="report-panel fraud-assistant">
                <div className="report-heading"><div><span>SAFETY ASSISTANT</span><h3>Multilingual help</h3></div><ShieldCheck size={17} /></div>
                <label>Language<select value={chatLanguage} onChange={(event) => setChatLanguage(event.target.value)}><option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option></select></label>
                <form onSubmit={sendChatMessage}><input value={chatMessage} onChange={(event) => setChatMessage(event.target.value)} placeholder="Ask about a link, call or payment..." /><button className="primary-button" disabled={busy}>Ask</button></form>
                {chatReply && <p className="chat-reply">{chatReply}</p>}
              </aside>
            </div>
            {fraudResult && <div className={`fraud-result risk-${fraudResult.riskLevel}`}><div><strong>Risk level: {fraudResult.riskLevel.toUpperCase()}</strong><span>Risk score: {fraudResult.riskScore}/100</span></div><p>{fraudResult.recommendation}</p><ul>{fraudResult.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul><small>{fraudResult.confirmedReports} confirmed · {fraudResult.pendingReports} pending community reports</small></div>}
          </section>}

          {page === 'issues' && user.role !== 'admin' && <section className="workspace-page issue-page"><div className="page-heading compact"><div><p className="platform-kicker">HELP AND SUPPORT</p><h1>Report an issue<em>.</em></h1><p>Send an availability, reservation or account problem to the MediConnect support team.</p></div></div><form className="issue-form" onSubmit={submitIssue}><label>Issue category<select value={issueForm.category} onChange={(event) => setIssueForm({ ...issueForm, category: event.target.value })}><option value="availability">Medicine availability</option><option value="reservation">Reservation</option><option value="account">Account access</option><option value="pharmacy">Pharmacy information</option><option value="other">Other</option></select></label><label>Subject<input required minLength="4" maxLength="140" value={issueForm.subject} onChange={(event) => setIssueForm({ ...issueForm, subject: event.target.value })} placeholder="Briefly describe the issue" /></label><label>Details<textarea required minLength="10" maxLength="4000" rows="5" value={issueForm.description} onChange={(event) => setIssueForm({ ...issueForm, description: event.target.value })} placeholder="Include what happened and where you saw it." /></label><button className="primary-button" disabled={busy}>Submit report <ArrowRight size={15} /></button></form><div className="issue-history"><h2>Your reports</h2>{(data.issues || []).map((item) => <article key={item._id}><span className={`status-tag ${item.status === 'resolved' ? 'accepted' : 'pending'}`}>{item.status.replace('_', ' ')}</span><strong>{item.subject}</strong><small>{item.category} · {new Date(item.created_at).toLocaleString()}</small></article>)}{(data.issues || []).length === 0 && <p>No issues have been reported from this account.</p>}</div></section>}

          {user.role === 'pharmacy' && !user.verified && page !== 'profile' && <section className="verification-pending"><span><Clock3 size={22} /></span><p className="platform-kicker">REGISTRATION UNDER REVIEW</p><h1>Thanks for joining.</h1><p>An administrator needs to verify your pharmacy registration before inventory management and reservations are enabled. You can update your submitted details from Pharmacy profile.</p><div><strong>Submitted pharmacy</strong><span>{currentPharmacy?.name}</span><span>{currentPharmacy?.address}</span><span>License {currentPharmacy?.license}</span></div></section>}

          {user.role === 'pharmacy' && page === 'profile' && currentPharmacy && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">PHARMACY DETAILS</p><h1>Pharmacy profile<em>.</em></h1><p>Keep public contact and location information accurate for patients.</p></div><span className={`status-tag ${user.verified ? 'accepted' : 'pending'}`}>{user.verified ? 'Verified' : 'Awaiting verification'}</span></div><form className="profile-editor" onSubmit={savePharmacyProfile}><label>Pharmacy name<input required minLength="2" maxLength="140" value={profileForm.name} onChange={(event) => setProfileForm({ ...profileForm, name: event.target.value })} /></label><label>Street address<input required minLength="5" value={profileForm.address} onChange={(event) => setProfileForm({ ...profileForm, address: event.target.value })} /></label><label>Contact phone<input required minLength="5" value={profileForm.phone} onChange={(event) => setProfileForm({ ...profileForm, phone: event.target.value })} /></label><label>Opening hours<input required value={profileForm.hours} onChange={(event) => setProfileForm({ ...profileForm, hours: event.target.value })} /></label><label>Latitude<input required type="number" min="-90" max="90" step="any" value={profileForm.lat} onChange={(event) => setProfileForm({ ...profileForm, lat: event.target.value })} /></label><label>Longitude<input required type="number" min="-180" max="180" step="any" value={profileForm.lng} onChange={(event) => setProfileForm({ ...profileForm, lng: event.target.value })} /></label><button className="primary-button" disabled={busy}>Save pharmacy details <ArrowRight size={15} /></button></form>{!user.verified && <p className="profile-review-note"><Clock3 size={14} /> Changes to a pending pharmacy profile remain subject to administrator review.</p>}</section>}

          {user.role === 'pharmacy' && user.verified && page === 'dashboard' && (
            <section className="workspace-page">
              <div className="page-heading compact"><div><p className="platform-kicker">PHARMACY OPERATIONS</p><h1>Inventory dashboard<em>.</em></h1><p>Stock position, expiry risk and medicine requests at a glance.</p></div><span className="verified-tag large"><ShieldCheck size={14} /> VERIFIED PHARMACY</span></div>
              <div className="metric-grid">
                {[
                  ['Total medicines', pharmacyInventory.length, 'Catalog entries stocked', Package],
                  ['Available medicines', pharmacyInventory.filter((item) => item.quantity > 0 && !item.expired).length, 'Currently reported in stock', Check],
                  ['Out of stock', pharmacyInventory.filter((item) => item.quantity === 0).length, 'Require replenishment', Siren],
                  ['Pending requests', pendingReservations.length, 'Reservations awaiting review', Clock3],
                ].map(([label, count, sub, Icon]) => <article className="metric-card" key={label}><div><span>{label}</span><Icon size={17} /></div><strong>{count}</strong><small>{sub}</small></article>)}
              </div>
              <div className="admin-overview-grid">
                <section className="report-panel"><div className="report-heading"><div><span>INVENTORY HEALTH</span><h3>Low stock items</h3></div><button onClick={() => setPage('inventory')}>Manage stock <ArrowRight size={14} /></button></div>{pharmacyInventory.filter((item) => item.quantity <= 5).slice(0, 5).map((item) => <div className="review-row" key={item.medicine_id}><span className="review-initial"><Package size={13} /></span><div><strong>{item.medicine_name}</strong><small>{item.quantity} units · {formatInr(item.price)} per pack</small></div><span className={`status-tag ${item.quantity === 0 ? 'rejected' : 'pending'}`}>{item.quantity === 0 ? 'Out of stock' : 'Low stock'}</span></div>)}{pharmacyInventory.filter((item) => item.quantity <= 5).length === 0 && <div className="small-empty">Inventory levels are healthy.</div>}</section>
                <section className="report-panel"><div className="report-heading"><div><span>EXPIRY MONITOR</span><h3>Upcoming expiry</h3></div><Clock3 size={17} /></div>{expiringInventory.slice(0, 5).map((item) => <div className="review-row" key={item.medicine_id}><span className="review-initial"><Clock3 size={13} /></span><div><strong>{item.medicine_name}</strong><small>Batch expires {dateLabel(item.expiry_date)}</small></div><span className="status-tag pending">Review</span></div>)}{expiringInventory.length === 0 && <div className="small-empty">No batches expire within 60 days.</div>}</section>
              </div>
            </section>
          )}

          {user.role === 'pharmacy' && user.verified && page === 'inventory' && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">PHARMACY STOCK CONTROL</p><h1>Inventory<em>.</em></h1><p>Update quantities, pricing and expiry dates. Changes reach patients immediately.</p></div><span className="verified-tag large"><ShieldCheck size={14} /> VERIFIED PHARMACY</span></div><form className="inventory-editor" onSubmit={saveInventory}><label>Medicine<select required value={inventoryForm.medicineId} onChange={(event) => { const item = pharmacyInventory.find((row) => row.medicine_id === event.target.value); setInventoryForm({ medicineId: event.target.value, quantity: item?.quantity ?? '', price: item?.price ?? '', expiryDate: item?.expiry_date || '' }); }}><option value="">Select medicine</option>{medicines.filter((medicine) => medicine.id === medicine.generic_name).map((medicine) => <option key={medicine.id} value={medicine.id}>{medicine.name} {medicine.strength} · {medicine.form}</option>)}</select></label><label>Quantity in stock<input type="number" min="0" step="1" required value={inventoryForm.quantity} onChange={(event) => setInventoryForm({ ...inventoryForm, quantity: event.target.value })} placeholder="0" /></label><label>Price per pack (₹)<input type="number" min="0" step="0.01" required value={inventoryForm.price} onChange={(event) => setInventoryForm({ ...inventoryForm, price: event.target.value })} placeholder="0.00" /></label><label>Batch expiry date<input type="date" required value={inventoryForm.expiryDate} onChange={(event) => setInventoryForm({ ...inventoryForm, expiryDate: event.target.value })} /></label><button className="primary-button" disabled={busy}>Update stock <ArrowRight size={15} /></button></form>{expiringInventory.length > 0 && <div className="expiry-alert"><Clock3 size={16} /><div><strong>{expiringInventory.length} item{expiringInventory.length === 1 ? '' : 's'} expiring within 60 days</strong><span>{expiringInventory.map((item) => `${item.medicine_name} (${dateLabel(item.expiry_date)})`).join(' · ')}</span></div></div>}<div className="table-wrap"><table><thead><tr><th>MEDICINE</th><th>AVAILABLE</th><th>PRICE / PACK</th><th>EXPIRY DATE</th><th>LAST UPDATED</th><th>STATUS</th></tr></thead><tbody>{pharmacyInventory.map((item) => <tr key={item.medicine_id}><td><strong>{item.medicine_name} {item.strength}</strong><small>{item.generic_name} · {item.form}</small></td><td><strong>{item.quantity}</strong> <span className="table-subtle">units</span></td><td>{formatInr(item.price)}</td><td><ExpiryTag date={item.expiry_date} /></td><td>{timeAgo(item.updated_at)}</td><td><span className={`status-tag ${item.expired ? 'rejected' : item.quantity === 0 ? 'rejected' : item.quantity <= 5 ? 'pending' : 'accepted'}`}>{item.expired ? 'Expired' : item.quantity === 0 ? 'Out of stock' : item.quantity <= 5 ? 'Low stock' : 'Available'}</span></td></tr>)}</tbody></table></div></section>}

          {user.role === 'pharmacy' && user.verified && page === 'requests' && <section className="workspace-page">
            <div className="page-heading compact"><div><p className="platform-kicker">PATIENT REQUESTS</p><h1>Reservations<em>.</em></h1><p>Accept reservations and respond to medicine availability requests.</p></div><span className="request-count">{pendingReservations.length} awaiting review</span></div>
            <div className="availability-request-list">
              {(data.availability_requests || []).map((item) => <article className="request-card" key={item.id}>
                <div className="request-symbol"><Search size={18} /></div>
                <div className="request-description"><span className={`status-tag ${item.status === 'open' ? 'pending' : 'accepted'}`}>{item.status}</span><h3>{item.medicine_name} {item.strength}</h3><p>{item.patient_name} · {item.patient_email}</p><span>{item.note || 'Patient requested stock availability'} · {new Date(item.created_at).toLocaleString()}</span></div>
                <div className="request-actions">{item.status === 'open' ? <><button className="accept-button" disabled={busy} onClick={() => updateAvailabilityRequestStatus(item.id, 'fulfilled')}><Check size={15} />Mark fulfilled</button><button className="reject-button" disabled={busy} onClick={() => updateAvailabilityRequestStatus(item.id, 'dismissed')}><X size={15} />Dismiss</button></> : <span className="decision-date">Updated {new Date(item.updated_at).toLocaleDateString()}</span>}</div>
              </article>)}
            </div>
            <div className="request-list">{(data.reservations || []).map((item) => <article className="request-card" key={item.id}><div className="request-symbol"><Package size={18} /></div><div className="request-description"><span className={`status-tag ${item.status}`}>{item.status}</span><h3>{item.medicine_name} {item.strength}</h3><p>{item.patient_name} · {item.patient_email}</p><span>{item.quantity} pack{item.quantity === 1 ? '' : 's'} requested · {new Date(item.created_at).toLocaleString()}</span></div><div className="request-actions">{item.status === 'pending' ? <><button className="accept-button" disabled={busy} onClick={() => updateReservationStatus(item.id, 'accepted')}><Check size={15} />Accept</button><button className="reject-button" disabled={busy} onClick={() => updateReservationStatus(item.id, 'rejected')}><X size={15} />Reject</button></> : <span className="decision-date">Updated {new Date(item.updated_at).toLocaleDateString()}</span>}</div></article>)}{data.reservations.length === 0 && <div className="empty-panel"><div><Package size={21} /></div><h3>No reservation requests</h3><p>Patient requests will appear here as soon as they are submitted.</p></div>}</div>
          </section>}

          {user.role === 'pharmacy' && user.verified && page === 'transfers' && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">PHARMACY NETWORK</p><h1>Stock transfers<em>.</em></h1><p>Coordinate stock with other verified pharmacies in the network.</p></div></div><form className="transfer-editor" onSubmit={submitTransfer}><label>Request from pharmacy<select required value={transferForm.donorId} onChange={(event) => setTransferForm({ ...transferForm, donorId: event.target.value })}><option value="">Choose a pharmacy</option>{pharmacies.filter((item) => item.verified && item.id !== user.pharmacy_id).map((item) => <option key={item.id} value={item.id}>{item.name} · {item.distance.toFixed(1)} km</option>)}</select></label><label>Medicine<select required value={transferForm.medicineId} onChange={(event) => setTransferForm({ ...transferForm, medicineId: event.target.value })}><option value="">Select medicine</option>{medicines.filter((medicine) => medicine.id === medicine.generic_name).map((medicine) => <option key={medicine.id} value={medicine.id}>{medicine.name} {medicine.strength}</option>)}</select></label><label>Quantity<input type="number" min="1" step="1" required value={transferForm.quantity} onChange={(event) => setTransferForm({ ...transferForm, quantity: event.target.value })} /></label><button className="primary-button">Send request <ArrowRight size={15} /></button></form><div className="request-list">{(data.transfers || []).map((transfer) => <article className="request-card" key={transfer.id}><div className="request-symbol transfer-symbol"><Truck size={18} /></div><div className="request-description"><span className={`status-tag ${transfer.status}`}>{transfer.status}</span><h3>{transfer.medicine_name}</h3><p>{transfer.from_name === currentPharmacy?.name ? `Requested from ${transfer.to_name}` : `Request from ${transfer.from_name}`}</p><span>{transfer.quantity} units · {new Date(transfer.created_at).toLocaleDateString()}</span></div><div className="request-actions">{transfer.status === 'pending' && transfer.to_pharmacy_id === user.pharmacy_id ? <><button className="accept-button" onClick={() => updateTransferStatus(transfer.id, 'accepted')}><Check size={15} />Accept</button><button className="reject-button" onClick={() => updateTransferStatus(transfer.id, 'rejected')}><X size={15} />Reject</button></> : <span className="decision-date">{transfer.status === 'pending' ? 'Awaiting response' : transfer.status}</span>}</div></article>)}{(data.transfers || []).length === 0 && <div className="empty-panel"><div><Truck size={21} /></div><h3>No transfer requests</h3><p>Requests to and from your pharmacy will appear here.</p></div>}</div></section>}

          {user.role === 'pharmacy' && user.verified && page === 'notifications' && <NotificationPage notifications={notifications} onMarkRead={markNotificationsRead} />}

          {user.role === 'admin' && page === 'overview' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">MEDICONNECT NETWORK</p><h1>Platform overview<em>.</em></h1><p>Registration, availability and demand across the pharmacy network.</p></div><a className="outline-button" href="/api/admin/report.csv"><Download size={15} /> Download inventory report</a></div><div className="metric-grid">{[['Patients', adminReport.counts.patients, 'Registered accounts', Users], ['Verified pharmacies', adminReport.counts.pharmacies, `${adminReport.counts.pendingPharmacies} awaiting review`, Building2], ['Low stock items', adminReport.counts.lowStock, 'Five packs or fewer', Package], ['Out of stock', adminReport.counts.outOfStock, 'Inventory entries at zero', Siren]].map(([label, count, sub, Icon]) => <article className="metric-card" key={label}><div><span>{label}</span><Icon size={17} /></div><strong>{count}</strong><small>{sub}</small></article>)}</div><div className="admin-overview-grid"><section className="report-panel"><div className="report-heading"><div><span>POPULAR REQUESTS</span><h3>Medicine demand</h3></div><Activity size={17} /></div>{adminReport.demand.map((item, index) => <div className="demand-row" key={item.id}><span>{item.name}</span><div><i style={{ width: `${Math.min(100, Math.max(item.requests * 25, item.requests ? 10 : 0))}%` }} /></div><strong>{item.requests}</strong></div>)}</section><section className="report-panel"><div className="report-heading"><div><span>REGISTRATION QUEUE</span><h3>Pharmacy review</h3></div><button onClick={() => setPage('pharmacies')}>View all <ArrowRight size={14} /></button></div>{adminReport.pharmacies.filter((pharmacy) => !pharmacy.verified).slice(0, 4).map((pharmacy) => <div className="review-row" key={pharmacy.id}><span className="review-initial">{pharmacy.name[0]}</span><div><strong>{pharmacy.name}</strong><small>{pharmacy.owner_email}</small></div><span className="status-tag pending">Pending</span></div>)}{adminReport.counts.pendingPharmacies === 0 && <div className="small-empty">No registrations waiting for review.</div>}</section></div><div className="report-panel activity-panel"><div className="report-heading"><div><span>INVENTORY AUDIT</span><h3>Recent stock activity</h3></div><button onClick={() => setPage('activity')}>Full activity <ArrowRight size={14} /></button></div><ActivityTable items={adminReport.activity.slice(0, 6)} /></div></section>}

          {user.role === 'admin' && page === 'pharmacies' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">NETWORK MANAGEMENT</p><h1>Pharmacies<em>.</em></h1><p>Verify registrations and monitor pharmacy profile details.</p></div><span className="request-count">{adminReport.counts.pendingPharmacies} pending verification</span></div><div className="table-wrap"><table><thead><tr><th>PHARMACY</th><th>CONTACT</th><th>LICENSE</th><th>MEDICINES STOCKED</th><th>STATUS</th><th>ACTION</th></tr></thead><tbody>{adminReport.pharmacies.map((pharmacy) => <tr key={pharmacy.id}><td><strong>{pharmacy.name}</strong><small>{pharmacy.address}</small></td><td>{pharmacy.owner_name}<small>{pharmacy.owner_email} · {pharmacy.phone}</small></td><td>{pharmacy.license}</td><td>{pharmacy.stocked_medicines}</td><td><span className={`status-tag ${pharmacy.verified ? 'accepted' : 'pending'}`}>{pharmacy.verified ? 'Verified' : 'Pending'}</span></td><td><button className={`table-action ${pharmacy.verified ? 'deactivate' : ''}`} onClick={() => togglePharmacyVerification(pharmacy, !pharmacy.verified)}>{pharmacy.verified ? 'Revoke' : 'Verify'}</button></td></tr>)}</tbody></table></div></section>}

          {user.role === 'admin' && page === 'patients' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">ACCOUNT MANAGEMENT</p><h1>Patients<em>.</em></h1><p>Patient accounts and request activity.</p></div><span className="request-count">{adminReport.patients.length} accounts</span></div><div className="table-wrap"><table><thead><tr><th>PATIENT</th><th>EMAIL</th><th>JOINED</th><th>RESERVATIONS</th><th>STATUS</th><th>ACTION</th></tr></thead><tbody>{adminReport.patients.map((patient) => <tr key={patient.id}><td><strong>{patient.name}</strong></td><td>{patient.email}</td><td>{new Date(patient.created_at).toLocaleDateString()}</td><td>{adminReport.reservations.filter((item) => item.patient_id === patient.id).length}</td><td><span className={`status-tag ${patient.active ? 'accepted' : 'rejected'}`}>{patient.active ? 'Active' : 'Deactivated'}</span></td><td><button className={`table-action ${patient.active ? 'deactivate' : ''}`} onClick={() => togglePatientStatus(patient, !patient.active)}>{patient.active ? 'Deactivate' : 'Activate'}</button></td></tr>)}</tbody></table></div></section>}

          {user.role === 'admin' && page === 'medicines' && adminReport && (
            <section className="workspace-page">
              <div className="page-heading compact"><div><p className="platform-kicker">CATALOG MONITORING</p><h1>Medicine listings<em>.</em></h1><p>Catalog entries and reported inventory across verified pharmacies.</p></div><span className="request-count">{adminReport.medicines.length} medicines</span></div>
              <form className="medicine-editor" onSubmit={submitMedicine}>
                <label>Catalog ID<input required pattern="[a-z0-9]+(-[a-z0-9]+)*" value={medicineForm.id} onChange={(event) => setMedicineForm({ ...medicineForm, id: event.target.value })} placeholder="e.g. medicine-brand" /></label>
                <label>Display name<input required minLength="2" value={medicineForm.name} onChange={(event) => setMedicineForm({ ...medicineForm, name: event.target.value })} /></label>
                <label>Generic name<input required minLength="2" value={medicineForm.genericName} onChange={(event) => setMedicineForm({ ...medicineForm, genericName: event.target.value })} /></label>
                <label>Strength<input required value={medicineForm.strength} onChange={(event) => setMedicineForm({ ...medicineForm, strength: event.target.value })} placeholder="500 mg" /></label>
                <label>Dosage form<input required value={medicineForm.form} onChange={(event) => setMedicineForm({ ...medicineForm, form: event.target.value })} placeholder="Tablets" /></label>
                <label>Category<input required value={medicineForm.category} onChange={(event) => setMedicineForm({ ...medicineForm, category: event.target.value })} /></label>
                <button className="primary-button" disabled={busy}>Add catalog medicine <Plus size={15} /></button>
              </form>
              <div className="catalog-search-row">
                <label className="catalog-search"><Search size={15} /><input aria-label="Search medicine catalog" value={medicineCatalogSearch} onChange={(event) => setMedicineCatalogSearch(event.target.value)} placeholder="Search name, generic, strength, or alias" /></label>
                <span className="request-count">{filteredCatalogMedicines.length} of {adminReport.medicines.length} medicines</span>
              </div>
              <div className="table-wrap"><table><thead><tr><th>MEDICINE</th><th>GENERIC NAME</th><th>FORM</th><th>PHARMACIES WITH STOCK</th><th>TOTAL REPORTED STOCK</th><th>STATUS</th></tr></thead><tbody>{filteredCatalogMedicines.length ? filteredCatalogMedicines.map((medicine) => <tr key={medicine.id}><td><strong>{medicine.name} {medicine.strength}</strong><small>{medicine.category}</small></td><td>{medicine.generic_name}</td><td>{medicine.form}</td><td>{medicine.pharmacies_with_stock}</td><td>{medicine.total_stock}</td><td><span className={`status-tag ${medicine.pharmacies_with_stock ? 'accepted' : 'rejected'}`}>{medicine.pharmacies_with_stock ? 'Available' : 'Unavailable'}</span></td></tr>) : <tr><td className="catalog-empty" colSpan="6">{catalogQuery ? `No catalog entries match "${medicineCatalogSearch}". Add it using the form above if it is missing.` : 'No medicines are in the catalog yet.'}</td></tr>}</tbody></table></div>
            </section>
          )}

          {user.role === 'admin' && page === 'activity' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">INVENTORY AUDIT TRAIL</p><h1>Stock activity<em>.</em></h1><p>Recorded updates, transfers and fulfilled reservations.</p></div><a className="outline-button" href="/api/admin/report.csv"><Download size={15} /> Download CSV</a></div><div className="table-wrap"><ActivityTable items={adminReport.activity} /></div></section>}

          {user.role === 'admin' && page === 'reservations' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">NETWORK ACTIVITY</p><h1>Reservations<em>.</em></h1><p>Patient requests and pharmacy decisions across the network.</p></div><span className="request-count">{adminReport.counts.reservations} total</span></div><div className="table-wrap"><table><thead><tr><th>MEDICINE</th><th>PATIENT</th><th>PHARMACY</th><th>QUANTITY</th><th>STATUS</th><th>REQUESTED</th></tr></thead><tbody>{adminReport.reservations.map((item) => <tr key={item.id}><td><strong>{item.medicine_name} {item.strength}</strong></td><td>{item.patient_name}<small>{item.patient_email}</small></td><td>{item.pharmacy_name}</td><td>{item.quantity}</td><td><span className={`status-tag ${item.status}`}>{item.status}</span></td><td>{new Date(item.created_at).toLocaleDateString()}</td></tr>)}</tbody></table></div></section>}

          {user.role === 'admin' && page === 'fraud' && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">COMMUNITY TRUST</p><h1>Fraud reports<em>.</em></h1><p>Confirm or dismiss suspicious links, phone numbers and payment requests.</p></div><span className="request-count">{fraudReports.length} reports</span></div><div className="table-wrap"><table><thead><tr><th>TYPE</th><th>VALUE</th><th>REPORTED BY</th><th>DETAILS</th><th>STATUS</th><th>ACTION</th></tr></thead><tbody>{fraudReports.map((item) => <tr key={item.id}><td>{item.item_type.replace('_', ' ')}</td><td><strong>{item.value}</strong></td><td>{item.reporter_name}<small>{item.reporter_email}</small></td><td className="issue-description-cell">{item.description || 'No details supplied'}</td><td><span className={`status-tag ${item.status === 'confirmed' ? 'accepted' : item.status === 'dismissed' ? 'rejected' : 'pending'}`}>{item.status}</span></td><td><select className="issue-status-select" value={item.status} onChange={(event) => updateFraudReportStatus(item.id, event.target.value)}><option value="pending">Pending</option><option value="confirmed">Confirm</option><option value="dismissed">Dismiss</option></select></td></tr>)}</tbody></table>{fraudReports.length === 0 && <div className="table-empty">No fraud reports have been submitted.</div>}</div></section>}

          {user.role === 'admin' && page === 'issues' && adminReport && <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">SUPPORT QUEUE</p><h1>Reported issues<em>.</em></h1><p>Review and resolve availability, reservation, account and pharmacy reports.</p></div><span className="request-count">{adminReport.counts.openIssues || 0} open</span></div><div className="table-wrap"><table><thead><tr><th>ISSUE</th><th>REPORTED BY</th><th>CATEGORY</th><th>DETAILS</th><th>REPORTED</th><th>STATUS</th></tr></thead><tbody>{(adminReport.issues || []).map((item) => <tr key={item._id}><td><strong>{item.subject}</strong></td><td>{item.reporter_name}<small>{item.reporter_email}</small></td><td>{item.category}</td><td className="issue-description-cell">{item.description}</td><td>{new Date(item.created_at).toLocaleDateString()}</td><td><select className="issue-status-select" value={item.status} onChange={(event) => updateIssueStatus(item._id, event.target.value)}><option value="open">Open</option><option value="in_review">In review</option><option value="resolved">Resolved</option></select></td></tr>)}</tbody></table>{(adminReport.issues || []).length === 0 && <div className="table-empty">No issue reports have been submitted.</div>}</div></section>}
        </div>
      </main>

      {reservation && activeMedicine && <div className="platform-modal-scrim" onMouseDown={(event) => { if (event.target === event.currentTarget) setReservation(null); }}><section className="platform-modal" role="dialog" aria-modal="true"><button className="modal-x" onClick={() => setReservation(null)} aria-label="Close"><X size={18} /></button><span className="modal-success-icon"><Check size={18} /></span><p className="platform-kicker">RESERVATION REQUEST</p><h2>Ask them to hold it.</h2><p className="modal-copy">The pharmacy must confirm your request before pickup. No payment is taken here.</p><div className="modal-item"><div><strong>{activeMedicine.name} {activeMedicine.strength}</strong><span>{reservation.name}</span></div><strong>{formatInr(Number(reservation.inventory.find((item) => item.medicine_id === activeMedicine.id)?.price || 0) * quantity)}</strong></div><div className="modal-quantity"><div><strong>Quantity</strong><span>{reservation.inventory.find((item) => item.medicine_id === activeMedicine.id)?.available} available</span></div><div><button onClick={() => setQuantity((value) => Math.max(1, value - 1))} aria-label="Decrease"><Minus size={14} /></button><b>{quantity}</b><button onClick={() => setQuantity((value) => Math.min(reservation.inventory.find((item) => item.medicine_id === activeMedicine.id)?.available || 1, value + 1))} aria-label="Increase"><Plus size={14} /></button></div></div><button className="primary-button modal-submit" disabled={busy} onClick={reserveMedicine}>Send reservation request <ArrowRight size={15} /></button></section></div>}
      {notice && <div className="platform-toast"><span><Check size={15} /></span>{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={14} /></button></div>}
    </div>
  );
}

function NavigationIcon() { return <MapPin size={13} />; }

function ExpiryTag({ date }) {
  const days = (new Date(`${date}T00:00:00`) - new Date()) / 86400000;
  const soon = days >= 0 && days <= 60;
  const expired = days < 0;
  return <span className={`expiry-date ${soon || expired ? 'expiry-soon' : ''}`}>{dateLabel(date)}{expired ? ' · Expired' : soon ? ' · Soon' : ''}</span>;
}

function NotificationPage({ notifications, onMarkRead }) {
  return <section className="workspace-page"><div className="page-heading compact"><div><p className="platform-kicker">ACCOUNT UPDATES</p><h1>Notifications<em>.</em></h1><p>Reservation decisions, stock availability and account updates.</p></div><button className="outline-button" onClick={onMarkRead}><CheckCheck size={15} /> Mark all read</button></div><div className="notification-list">{notifications.map((item) => <article className={`notification-row ${item.read ? '' : 'unread'}`} key={item.id}><span className={`notification-symbol ${item.type.includes('stock') || item.type === 'availability' ? 'stock' : ''}`}><Bell size={16} /></span><div><strong>{item.title}</strong><p>{item.message}</p><time>{new Date(item.created_at).toLocaleString()}</time></div>{!item.read && <i />}</article>)}{notifications.length === 0 && <div className="empty-panel"><div><Bell size={20} /></div><h3>You're all caught up</h3><p>Important updates will appear here.</p></div>}</div></section>;
}

function ActivityTable({ items }) {
  return <table><thead><tr><th>TIME</th><th>PHARMACY</th><th>MEDICINE</th><th>ACTIVITY</th><th>QUANTITY</th></tr></thead><tbody>{items.map((item) => <tr key={item.id}><td>{new Date(item.created_at).toLocaleString()}</td><td>{item.pharmacy_name}</td><td><strong>{item.medicine_name}</strong> {item.strength}</td><td><span className="activity-name">{item.action.replaceAll('_', ' ')}</span></td><td className={item.quantity < 0 ? 'quantity-negative' : ''}>{item.quantity > 0 && item.action === 'stock_updated' ? item.quantity : `${item.quantity > 0 ? '+' : ''}${item.quantity}`}</td></tr>)}</tbody></table>;
}

export default App;