(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const map = L.map('map', { zoomSnap: 0.25 }).setView([0, 25], 3);
  map.attributionControl.setPrefix('');
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);
  let pts = [], drawing = false, last = null;
  const shape = L.polygon([], { color: '#b7791f', weight: 2.5, fillOpacity: 0.08 }).addTo(map);
  const say = t => { $('status').textContent = t; };
  function buttons() {
    $('draw').hidden = drawing; $('finish').hidden = !drawing; $('clear').hidden = !pts.length;
    $('finish').disabled = pts.length < 3; $('run').disabled = drawing || pts.length < 3;
    $('map').classList.toggle('drawing', drawing);
  }
  map.on('click', e => { if (!drawing) return; pts.push([e.latlng.lat, e.latlng.lng]); shape.setLatLngs(pts); buttons(); });
  $('draw').onclick = () => { pts = []; shape.setLatLngs(pts); drawing = true; say('Click the corners of the site on the map, then Finish.'); buttons(); };
  $('finish').onclick = () => { drawing = false; say(`${pts.length} corners. Check this site, or start again.`); buttons(); };
  $('clear').onclick = () => { pts = []; drawing = false; shape.setLatLngs(pts); $('out').innerHTML = ''; say('Draw a boundary to begin. Up to 400 km².'); buttons(); };
  $('file').onchange = async e => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      let g = JSON.parse(await f.text());
      if (g.type === 'FeatureCollection') g = g.features.find(x => x.geometry && /Polygon/.test(x.geometry.type));
      if (g.type === 'Feature') g = g.geometry;
      const ring = g.type === 'Polygon' ? g.coordinates[0] : g.coordinates[0][0];
      pts = ring.map(p => [p[1], p[0]]); drawing = false; shape.setLatLngs(pts); map.fitBounds(shape.getBounds().pad(0.3));
      if (!$('name').value) $('name').value = f.name.replace(/\.[^.]+$/, '');
      say(`${pts.length} corners read from ${f.name}.`);
    } catch (err) { say('That file holds no outline this page can read: it needs a GeoJSON Polygon.'); }
    buttons();
  };
  const blobLink = (text, type, name, label) => `<a class="dl" download="${esc(name)}" href="${URL.createObjectURL(new Blob([text], { type }))}"><button type="button">${esc(label)}</button></a>`;
  function show(r) {
    const tables = r.tables.map(t => `<h2>${esc(t.title)}</h2><table><tr>${t.head.map(h => `<th>${esc(h)}</th>`).join('')}</tr>${t.rows.map(row => `<tr>${row.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</table>${t.note ? `<p class="small">${esc(t.note)}</p>` : ''}`).join('');
    const slug = (r.name || 'site').replace(/[^\w -]+/g, '').trim().replace(/\s+/g, '_') || 'site';
    $('out').innerHTML = `<p class="headline">${esc(r.headline)}</p>
      ${r.offline ? '<p class="check">This service is running without a connection: the map layers are invented and the ground is taken as flat.</p>' : ''}
      <div class="tiles">${r.tiles.map(t => `<div class="tile"><small>${esc(t.k)}</small><b>${esc(t.v)}</b><small>${esc(t.s || '')}</small></div>`).join('')}</div>
      ${r.cautions.map(c => `<p class="check">${esc(c)}</p>`).join('')}
      <div class="downloads">${blobLink(r.boundary_geojson, 'application/geo+json', slug + '_boundary.geojson', 'Boundary for the desktop program')}
        ${blobLink(r.decision_record_html, 'text/html', slug + '_decision_record.html', 'Decision record (one page)')}
        ${blobLink(r.site_check_geojson, 'application/geo+json', slug + '_site_check.geojson', 'What the map showed (GIS file)')}</div>
      ${tables}
      ${r.map_png ? `<img class="result" alt="Map of the boundary with the land ruled out and what the map shows" src="${r.map_png}">` : ''}
      <h2>What this rests on</h2><ul class="small">${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>
      <p class="small">To go further, open the desktop program, start a project and choose the boundary file under Layout and energy.</p>`;
  }
  $('run').onclick = async () => {
    $('run').disabled = true; say('Checking: asking the map and the terrain for this area. This takes up to a minute ...'); $('out').innerHTML = '';
    try {
      const res = await fetch('/api/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ring: pts, name: $('name').value }) });
      const r = await res.json();
      if (!res.ok) throw new Error(r.error || 'The check failed.');
      last = r; show(r); say('Done. Nothing was kept on the server: download what you want to keep.');
    } catch (err) { $('out').innerHTML = `<p class="err">${esc(err.message)}</p>`; say('The check did not finish.'); }
    buttons();
  };
  buttons();
})();
