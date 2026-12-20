(function () {
  'use strict';

  const AUTH_STORAGE_KEY = 'demo_admin_basic_auth';

  function getApiBase() {
    const { protocol, hostname, port } = window.location;
    if (protocol === 'file:') {
      return 'http://127.0.0.1:8000';
    }
    if ((hostname === '127.0.0.1' || hostname === 'localhost') && port && false) {
      return 'http://127.0.0.1:8000';
    }
    return '';
  }

  const PROGRAM_LABELS = {
    'btech-cse': 'B.Tech — CSE',
    'btech-aids': 'B.Tech — AI & Data Science',
    'btech-ece': 'B.Tech — ECE',
    'btech-eee': 'B.Tech — EEE',
    'btech-me': 'B.Tech — Mechanical',
    mtech: 'M.Tech — CSE / VLSI',
    mba: 'MBA — Tech & Analytics'
  };

  const TOPIC_LABELS = {
    admissions: 'Admissions Inquiry',
    academics: 'Academic Departments',
    placements: 'Campus Placements',
    'campus-tour': 'Schedule a Campus Visit',
    other: 'General Question'
  };

  const STATUS_OPTIONS = [
    { value: 'new', label: 'New' },
    { value: 'contacted', label: 'Contacted' },
    { value: 'resolved', label: 'Resolved' }
  ];

  function getStoredAuthHeader() {
    return sessionStorage.getItem(AUTH_STORAGE_KEY) || '';
  }

  function setStatusMessage(type, text) {
    const statusEl = document.getElementById('submissions-status');
    if (!statusEl) return;
    if (!text) {
      statusEl.className = 'form-status';
      statusEl.textContent = '';
      return;
    }
    statusEl.className = `form-status ${type}`;
    statusEl.textContent = text;
  }

  function showAuthCard(visible) {
    const card = document.getElementById('admin-auth-card');
    if (card) {
      card.style.display = visible ? 'block' : 'none';
    }
  }

  async function apiFetch(path, options = {}) {
    const apiBase = getApiBase();
    const headers = new Headers(options.headers || {});
    const storedAuth = getStoredAuthHeader();
    if (storedAuth && !headers.has('Authorization')) {
      headers.set('Authorization', storedAuth);
    }

    const response = await fetch(`${apiBase}${path}`, {
      ...options,
      headers,
      credentials: apiBase ? 'omit' : 'same-origin'
    });

    if (response.status === 401) {
      sessionStorage.removeItem(AUTH_STORAGE_KEY);
      showAuthCard(true);
      throw new Error('AUTH_REQUIRED');
    }

    return response;
  }

  function createCell(text) {
    const td = document.createElement('td');
    td.textContent = text || '—';
    return td;
  }

  function createStatusCell(resource, record) {
    const td = document.createElement('td');
    const select = document.createElement('select');
    select.className = `status-select status-${record.status || 'new'}`;
    select.setAttribute('aria-label', `Status for ${resource} #${record.id}`);

    STATUS_OPTIONS.forEach((opt) => {
      const option = document.createElement('option');
      option.value = opt.value;
      option.textContent = opt.label;
      if ((record.status || 'new') === opt.value) {
        option.selected = true;
      }
      select.appendChild(option);
    });

    select.addEventListener('change', async () => {
      const nextStatus = select.value;
      select.disabled = true;
      try {
        const res = await apiFetch(`/api/${resource}/${record.id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status: nextStatus })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.success) {
          setStatusMessage('error', data.detail || 'Could not update status.');
          await loadSubmissions();
          return;
        }
        select.className = `status-select status-${nextStatus}`;
        setStatusMessage('success', data.message);
      } catch (err) {
        if (err.message !== 'AUTH_REQUIRED') {
          setStatusMessage('error', 'Failed to update status.');
        }
      } finally {
        select.disabled = false;
      }
    });

    td.appendChild(select);
    return td;
  }

  function createDeleteCell(resource, record) {
    const td = document.createElement('td');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn-delete';
    btn.textContent = 'Delete';
    btn.addEventListener('click', async () => {
      if (!window.confirm(`Delete ${resource === 'admissions' ? 'admission inquiry' : 'contact message'} #${record.id}?`)) {
        return;
      }
      btn.disabled = true;
      try {
        const res = await apiFetch(`/api/${resource}/${record.id}`, { method: 'DELETE' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.success) {
          setStatusMessage('error', data.detail || 'Could not delete record.');
          return;
        }
        setStatusMessage('success', data.message);
        await loadSubmissions();
      } catch (err) {
        if (err.message !== 'AUTH_REQUIRED') {
          setStatusMessage('error', 'Failed to delete record.');
        }
      } finally {
        btn.disabled = false;
      }
    });
    td.appendChild(btn);
    return td;
  }

  function renderTableBody(tbodyId, resource, records, mapCells, emptyColSpan, emptyText) {
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return;
    tbody.textContent = '';

    if (!records || records.length === 0) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = emptyColSpan;
      td.className = 'empty-state';
      td.textContent = emptyText;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    records.forEach((record) => {
      const tr = document.createElement('tr');
      mapCells(record).forEach((value) => tr.appendChild(createCell(value)));
      tr.appendChild(createStatusCell(resource, record));
      tr.appendChild(createCell(record.created_at));
      tr.appendChild(createDeleteCell(resource, record));
      tbody.appendChild(tr);
    });
  }

  function getFilterQuery() {
    const q = (document.getElementById('filter-search')?.value || '').trim();
    const status = document.getElementById('filter-status')?.value || '';
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (status) params.set('status', status);
    const qs = params.toString();
    return qs ? `?${qs}` : '';
  }

  async function loadSubmissions() {
    const admissionsCountEl = document.getElementById('admissions-count');
    const contactCountEl = document.getElementById('contact-count');
    const query = getFilterQuery();

    try {
      const [admissionsRes, contactRes] = await Promise.all([
        apiFetch(`/api/admissions${query}`),
        apiFetch(`/api/contact${query}`)
      ]);

      showAuthCard(false);
      const admissionsData = await admissionsRes.json();
      const contactData = await contactRes.json();

      const admissions = admissionsData.records || [];
      const contacts = contactData.records || [];

      if (admissionsCountEl) admissionsCountEl.textContent = String(admissions.length);
      if (contactCountEl) contactCountEl.textContent = String(contacts.length);

      renderTableBody(
        'admissions-tbody',
        'admissions',
        admissions,
        (r) => [
          `#${r.id}`,
          r.full_name,
          r.email,
          r.phone,
          PROGRAM_LABELS[r.program] || r.program,
          r.qualifications,
          r.message
        ],
        10,
        'No admission inquiries match the current filter.'
      );

      renderTableBody(
        'contact-tbody',
        'contact',
        contacts,
        (r) => [
          `#${r.id}`,
          r.name,
          r.email,
          TOPIC_LABELS[r.topic] || r.topic,
          r.message
        ],
        8,
        'No contact messages match the current filter.'
      );
    } catch (err) {
      if (err.message === 'AUTH_REQUIRED') {
        setStatusMessage('error', 'Admin sign-in required to view stored submissions.');
      } else {
        setStatusMessage(
          'error',
          'Could not reach the FastAPI server at http://127.0.0.1:8000. Run "python main.py" and try again.'
        );
      }
    }
  }

  async function downloadCsv(dataset) {
    const query = getFilterQuery();
    try {
      const res = await apiFetch(`/api/export/${dataset}.csv${query}`);
      if (!res.ok) {
        setStatusMessage('error', 'Could not export CSV.');
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `demo_${dataset}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      if (err.message !== 'AUTH_REQUIRED') {
        setStatusMessage('error', 'Failed to export CSV.');
      }
    }
  }

  async function triggerBackup() {
    const btn = document.getElementById('backup-db-btn');
    if (btn) btn.disabled = true;
    try {
      const res = await apiFetch('/api/backup', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.success) {
        setStatusMessage('error', data.detail || 'Backup failed.');
        return;
      }
      setStatusMessage('success', data.message);
    } catch (err) {
      if (err.message !== 'AUTH_REQUIRED') {
        setStatusMessage('error', 'Backup failed. Ensure FastAPI is running.');
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadSubmissions();

    document.getElementById('refresh-submissions')?.addEventListener('click', () => {
      setStatusMessage('', '');
      loadSubmissions();
    });
    document.getElementById('filter-status')?.addEventListener('change', loadSubmissions);
    document.getElementById('export-admissions-btn')?.addEventListener('click', () => downloadCsv('admissions'));
    document.getElementById('export-contact-btn')?.addEventListener('click', () => downloadCsv('contact'));
    document.getElementById('backup-db-btn')?.addEventListener('click', triggerBackup);

    let searchTimer = null;
    document.getElementById('filter-search')?.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadSubmissions, 220);
    });

    document.getElementById('admin-auth-form')?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const username = document.getElementById('admin-username')?.value || '';
      const password = document.getElementById('admin-password')?.value || '';
      const token = btoa(`${username}:${password}`);
      sessionStorage.setItem(AUTH_STORAGE_KEY, `Basic ${token}`);
      setStatusMessage('', '');
      await loadSubmissions();
    });
  });
})();
