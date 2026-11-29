const {$, esc, setConnection, showError} = window.SHC;
let users = [];
let filter = 'all';

const isPerson = user => user.role !== 'Sistema';
function badge(value, kind = '') { return `<span class="badge ${kind}">${esc(value)}</span>`; }
function renderUsers() {
  const query = $('user-search').value.trim().toLocaleLowerCase('es');
  const visible = users.filter(user => {
    if (filter === 'people' && !isPerson(user)) return false;
    if (filter === 'system' && isPerson(user)) return false;
    const haystack = [user.username, user.primary_group, user.role, user.shell, user.home, ...user.groups].join(' ').toLocaleLowerCase('es');
    return haystack.includes(query);
  });
  $('users-body').innerHTML = visible.map(user => `<tr>
    <td><strong class="username">${esc(user.username)}</strong></td>
    <td>${user.uid}</td><td>${esc(user.primary_group)}</td>
    <td class="groups">${user.groups.map(group => badge(group)).join(' ')}</td>
    <td>${badge(user.role, user.role === 'Sistema' ? 'neutral' : 'role')}</td>
    <td><code>${esc(user.shell)}</code></td><td><code>${esc(user.home)}</code></td>
    <td>${esc(user.last_access)}</td>
    <td>${badge(user.state, user.state === 'En línea' ? 'online-badge' : user.state === 'Sin login' ? 'disabled-badge' : 'active-badge')}</td>
  </tr>`).join('') || '<tr><td colspan="9" class="empty">No hay usuarios que coincidan con el filtro.</td></tr>';
  const people = users.filter(isPerson).length;
  $('count-all').textContent = users.length;
  $('count-people').textContent = people;
  $('count-system').textContent = users.length - people;
  $('users-summary').textContent = `${visible.length} de ${users.length} usuarios`;
}
async function refreshUsers() {
  try {
    const response = await fetch('/api/users', {cache: 'no-store'});
    if (!response.ok) throw new Error('Collector no disponible');
    const payload = await response.json();
    users = payload.users || [];
    $('active-sessions').innerHTML = (payload.sessions || []).map(session => `<tr>
      <td>${esc(session.user)}</td><td>${esc(session.ssh ? 'SSH' : session.service)} · ${esc(session.device || 'Sin TTY')}</td>
      <td>${esc(session.address || '—')}<br><small>${esc(session.network)}</small></td>
      <td>${esc(session.timestamp)}<br><small>${esc(session.state)}</small></td>
      <td>${session.previous ? esc(session.previous.timestamp + ' · ' + session.previous.address) : 'No registrada'}</td></tr>`).join('') || '<tr><td colspan="5">Sin sesiones registradas por logind.</td></tr>';
    renderUsers();
    setConnection(true, payload.system?.hostname, payload.system?.uptime_seconds);
    showError(false);
  } catch (_) { setConnection(false); showError(true); }
}
$('user-search').addEventListener('input', renderUsers);
document.querySelectorAll('.filter').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('.filter').forEach(item => item.classList.remove('active'));
  button.classList.add('active');
  filter = button.dataset.filter;
  renderUsers();
}));
refreshUsers();
setInterval(refreshUsers, 5000);

async function refreshWebSessions() {
  try {
    const response = await fetch('/api/web-sessions', {cache:'no-store', signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error();
    const {sessions} = await response.json();
    $('web-sessions').innerHTML = sessions.map(session => `<div class="row"><span><strong>${esc(session.username)}</strong><br><small title="${esc(session.user_agent)}">${esc(session.client_ip || 'Origen pendiente de nuevo inicio')}</small></span><span>Última actividad · ${esc(new Date(session.last_activity * 1000).toLocaleString('es-AR'))}</span></div>`).join('') || 'Sin sesiones activas.';
  } catch (_) { $('web-sessions').textContent = 'No se pudieron consultar las sesiones.'; }
}
refreshWebSessions();
setInterval(refreshWebSessions, 5000);
