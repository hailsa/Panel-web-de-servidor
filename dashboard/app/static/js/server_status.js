const {$, size, esc, row, setConnection, showError} = window.SHC;
const valueOr = value => value === null || value === undefined || value === '' ? 'No disponible' : value;
const temperature = value => value === null || value === undefined ? 'No disponible' : `${Number(value).toFixed(1)} °C`;
function statusClass(state) { return ['active', 'running', 'up'].includes(String(state).toLowerCase()) ? 'status' : 'muted'; }

const charts = new Map();
function recordChart(id, value, unit) {
  const series = [...(charts.get(id) || []), {value, time: Date.now()}].slice(-100);
  charts.set(id, series);
  const canvas = $(id);
  const scale = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = 126;
  if (width < 40) return;
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const numbers = series.map(point => point.value).filter(Number.isFinite);
  const theme = getComputedStyle(canvas);
  ctx.fillStyle = theme.color;
  ctx.font = '12px sans-serif';
  if (!numbers.length) { ctx.fillText('Sin medición', 8, 24); return; }
  const low = Math.min(...numbers), high = Math.max(...numbers);
  const span = Math.max(high - low, unit === 'V' ? 0.1 : 1);
  ctx.fillText(high.toFixed(1) + ' ' + unit, 8, 13);
  ctx.fillText(low.toFixed(1) + ' ' + unit, 8, height - 12);
  ctx.fillText('5 min', 8, height - 1);
  ctx.fillText('Ahora', width - 42, height - 1);
  ctx.strokeStyle = theme.getPropertyValue('--accent').trim() || '#55d9a2';
  ctx.lineWidth = 2;
  ctx.beginPath();
  let connected = false;
  for (const point of series) {
    if (!Number.isFinite(point.value)) { connected = false; continue; }
    const x = 57 + (width - 63) * Math.max(0, 1 - (series.at(-1).time - point.time) / 300000);
    const y = height - 20 - ((point.value - low) / span) * (height - 36);
    if (connected) ctx.lineTo(x, y);
    else { ctx.moveTo(x, y); ctx.lineTo(x - 1, y); }
    connected = true;
  }
  ctx.stroke();
}

function renderStatus(data) {
  const snapshot = data;
  $('cpu-power').textContent = Number.isFinite(data.cpu_watts) ? data.cpu_watts.toFixed(1) + ' W' : 'No disponible';
  const ports = [...new Map(data.ports.map(port => [port.protocol + ':' + port.port + ':' + port.service, port])).values()];
  $('host-ports').innerHTML = ports.map(port => row(esc(port.protocol.toUpperCase()) + ' ' + port.port, port.service || port.process || 'Sin identificar')).join('') || row('Puertos', 'Sin datos');
  const systemTemp = snapshot.temperatures.find(item => /acpi|system|motherboard|temp1/i.test(`${item.source} ${item.label}`));
  const voltage = data.voltages[0];
  recordChart('chart-temp', snapshot.cpu.temperature_c, '°C');
  recordChart('chart-power', data.cpu_watts, 'W');
  recordChart('chart-voltage', voltage?.volts, 'V');
  $('status-cpu-temp').textContent = temperature(snapshot.cpu.temperature_c);
  $('status-cpu-health').textContent = snapshot.cpu.temperature_c == null ? 'Sensor no detectado' : snapshot.cpu.temperature_c < 75 ? 'Normal' : 'Temperatura elevada';
  $('status-system-temp').textContent = systemTemp ? temperature(systemTemp.current_c) : 'No disponible';
  $('status-voltage').textContent = voltage ? `${voltage.volts.toFixed(2)} V` : 'No disponible';
  $('status-voltage-label').textContent = voltage ? `${voltage.label} · ${voltage.source}` : 'Sensor no detectado';

  $('physical-disks').innerHTML = data.physical_disks.map(disk => `<div class="disk-detail">
    <div><strong>${esc(disk.path)} · ${esc(disk.model)}</strong><small>${size(disk.size)} · ${disk.rotational ? 'HDD' : 'SSD'} · ${esc(disk.transport)} · Serie ${esc(disk.serial)}</small></div>
    <div><span class="badge ${disk.state === 'running' ? 'online-badge' : 'neutral'}">${esc(disk.state)}</span><small>SMART: ${esc(disk.smart.available ? disk.smart.passed === false ? 'Fallo detectado' : disk.smart.warnings?.length ? 'Con alertas' : disk.smart.passed === true ? 'Correcto' : 'Salud no informada' : disk.smart.reason)}</small><small>${esc([disk.smart.hours == null ? null : disk.smart.hours + ' h', disk.smart.cycles == null ? null : disk.smart.cycles + ' encendidos', disk.smart.temperature == null ? null : disk.smart.temperature + ' °C', disk.smart.wear_percent == null ? null : disk.smart.wear_percent + '% usado', ...(disk.smart.warnings || [])].filter(Boolean).join(' · '))}</small>${disk.smart.details ? `<details><summary>Detalles SMART</summary>${Object.entries(disk.smart.details).map(([label, value]) => row(label, value)).join('') || 'El disco no informó atributos adicionales.'}</details>` : ''}</div>
  </div>`).join('') || row('Discos físicos', 'No disponibles', 'muted');

  const raid = snapshot.raid;
  $('raid-detail').innerHTML = raid.configured
    ? row('Estado', 'Configurado', 'status') + (raid.arrays || []).map(array => row(array.name || 'Array', array.state || 'Detectado', 'status')).join('')
    : '<div class="empty-state"><strong>Sin RAID configurado</strong><p>No se detectaron arreglos mdadm en este servidor.</p></div>';
  $('sensor-detail').innerHTML = snapshot.temperatures.map(item => row(`${item.source} · ${item.label}`, temperature(item.current_c), 'status')).join('')
    + snapshot.fans.map(item => row(`${item.source} · ${item.label}`, `${item.rpm} RPM`, 'status')).join('')
    + data.voltages.map(item => row(`${item.source} · ${item.label}`, `${item.volts.toFixed(2)} V`, 'status')).join('')
    || row('Sensores', 'No disponibles', 'muted');

  const hardware = data.hardware;
  $('hardware-pci').innerHTML = (hardware.pci_devices || []).map(device => `<li>${esc(device)}</li>`).join('') || '<li>No disponibles</li>';
  $('hardware-detail').innerHTML = `<dt>Modelo</dt><dd>${esc(hardware.system_vendor)} ${esc(hardware.system_model)}</dd>
    <dt>Placa base</dt><dd>${esc(hardware.board_vendor)} ${esc(hardware.board_name)} ${esc(hardware.board_version)}</dd>
    <dt>BIOS</dt><dd>${esc(hardware.bios_vendor)} ${esc(hardware.bios_version)} · ${esc(hardware.bios_date)}</dd>
    <dt>Procesador</dt><dd>${esc(snapshot.system.cpu_model)}</dd>
    <dt>Núcleos / hilos</dt><dd>${snapshot.system.cpu_physical_cores ?? "—"} / ${snapshot.system.cpu_count}</dd>
    <dt>Memoria</dt><dd>${size(snapshot.memory.total)}</dd>
    ${(hardware.memory_modules || []).map(module => `<dt>${esc(module.Locator || 'Ranura de memoria')}</dt><dd>${esc(Object.entries(module).filter(([key, value]) => key !== 'Locator' && value !== 'Unknown').map(([, value]) => value).join(' · '))}</dd>`).join('')}
    <dt>Arranque</dt><dd>${esc(snapshot.system.boot_mode)}</dd>
    <dt>Sistema</dt><dd>${esc(snapshot.system.os)} · ${esc(snapshot.system.architecture)}</dd>`;
  $('service-detail').innerHTML = data.services.map(service => row(service.name, service.state, statusClass(service.state))).join('');
  $('docker-detail').innerHTML = snapshot.docker.available
    ? snapshot.docker.containers.map(container => row(container.name, container.status, container.state === 'running' ? 'status' : 'muted')).join('') || row('Docker', 'Sin contenedores', 'muted')
    : row('Docker', valueOr(snapshot.docker.reason), 'muted');
  $('vm-detail').innerHTML = snapshot.virtual_machines.available
    ? (snapshot.virtual_machines.machines || []).map(machine => row(machine.name, machine.state === 'running' ? 'En ejecución' : machine.state === 'shut off' ? 'Apagada' : machine.state === 'paused' ? 'Pausada' : machine.state, statusClass(machine.state))).join('') || row('Virtualización', 'Sin máquinas', 'muted')
    : `<div class="empty-state"><strong>No detectadas</strong><p>${esc(snapshot.virtual_machines.reason || 'No hay proveedor de virtualización disponible.')}</p></div>`;
  setConnection(true, snapshot.system.hostname, snapshot.system.uptime_seconds);
  showError(false);
}
let loading = false;
async function refreshStatus() {
  if (loading) return;
  loading = true;
  try {
    const response = await fetch('/api/server-status', {cache: 'no-store', signal: AbortSignal.timeout(9000)});
    if (!response.ok) throw new Error('Collector no disponible');
    renderStatus(await response.json());
  } catch (_) { setConnection(false); showError(true); }
  finally { loading = false; }
}
refreshStatus();
setInterval(() => { if (!document.hidden) refreshStatus(); }, 3000);
