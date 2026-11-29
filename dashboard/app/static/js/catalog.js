(() => {
  const {$, esc, size} = window.SHC;
  const section = $('catalog').dataset.section;
  let data;
  const labels = {
    services: ['Unidad', 'Descripción', 'Estado', 'Subestado', 'Inicio'],
    storage: ['Dispositivo', 'Tipo', 'Capacidad', 'Formato', 'Puntos de montaje', 'Libre', 'Ocupado'],
    applications: ['Aplicación', 'Equipo', 'Estado', 'Acceso']
  };
  const flatten = (items, depth = 0) => items.flatMap(item => [
    {...item, depth}, ...flatten(item.children || [], depth + 1)
  ]);
  function render() {
    if (!data) return;
    const query = $('catalog-filter').value.toLowerCase();
    const state = $('catalog-state')?.value;
    const items = section === 'storage' ? flatten(data.blockdevices || []) : data[section] || [];
    const rows = items.filter(item => JSON.stringify(item).toLowerCase().includes(query)
      && (!state || (section === 'services' ? item.active : item.online === null ? 'unknown' : item.online ? 'active' : 'inactive') === state));
    const cells = values => values.map(value => '<td>' + esc(value ?? '—') + '</td>').join('');
    $('catalog-body').innerHTML = '<table><thead><tr>' + labels[section].map(label => '<th>' + label + '</th>').join('')
      + '</tr></thead><tbody>' + rows.map(item => {
        if (section === 'services') return '<tr>' + cells([item.unit, item.description, item.active, item.sub, item.enabled]) + '</tr>';
        if (section === 'storage') return '<tr>' + cells([
          (item.depth ? '↳ '.repeat(item.depth) : '') + item.name, item.type, size(item.size),
          item.fstype, (item.mountpoints || []).filter(Boolean).join(' · '), item.fsavail == null ? '—' : size(item.fsavail), item['fsuse%']
        ]) + '</tr>';
        return '<tr>' + cells([item.name, item.location, item.online === null ? 'Sin datos del invitado' : item.online ? 'Disponible por TCP' : 'No responde'])
          + '<td>' + (item.online && /^https?:\/\//i.test(item.url)
            ? '<a class="catalog-open" target="_blank" rel="noopener noreferrer" href="' + esc(item.url) + '">Abrir ↗</a>' : '—') + '</td></tr>';
      }).join('') + '</tbody></table>';
    $('catalog-status').textContent = !items.length && section === 'applications'
      ? 'Todavía no hay aplicaciones configuradas.' : rows.length + ' resultados';
  }
  const live = window.SHC.createLiveRefresh({
    load: async () => {
      const response = await fetch('/api/catalog/' + section, {cache:'no-store', signal:AbortSignal.timeout(8000)});
      if (!response.ok) throw new Error();
      return response.json();
    },
    render: result => { data = result; render(); },
    onError: () => { $('catalog-status').textContent = 'No se pudo actualizar el inventario.'; },
    blocked: () => document.hidden, interval: 5000
  });
  $('catalog-filter').oninput = render;
  if ($('catalog-state')) $('catalog-state').onchange = render;
  $('catalog-refresh').onclick = () => live.request();
  live.request();
})();
