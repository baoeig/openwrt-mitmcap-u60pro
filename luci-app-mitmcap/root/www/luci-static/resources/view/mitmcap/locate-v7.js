'use strict';
'require view';
'require uci';
'require rpc';
'require poll';
'require ui';
'require mitmcap.messages as messages';

const callStatus = rpc.declare({ object: 'mitmcap', method: 'status' });
const callRelocSet = rpc.declare({
	object: 'mitmcap', method: 'set_reloc',
	params: [ 'enabled', 'latitude', 'longitude', 'accuracy', 'random_radius' ]
});

const DEFAULT_LAT = 22.544577;
const DEFAULT_LON = 113.94114;
const LEAFLET_CSS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
const LEAFLET_JS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
// LuCI exposes its own global L (url helpers). Leaflet also registers window.L,
// so keep the LuCI object aside and give Leaflet a private reference.
const LUCI_L = window.L;

const CSS = `
.mc-loc-root { display:block !important }
.mc-loc-root > * { margin:0 !important }
.mc-loc-top { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 1rem; padding-bottom:1rem }
.mc-loc-state { display:flex; align-items:center; gap:.5rem; font-weight:bold }
.mc-loc-dot { width:.5rem; height:.5rem; border-radius:50%; background:currentColor }
.mc-loc-on .mc-loc-dot { color:#2a9d5c }
.mc-loc-off .mc-loc-dot { color:#888 }
.mc-loc-meta { display:flex; flex-wrap:wrap; gap:0 1rem; font-size:.875rem; color:var(--muted-text, #888) }
.mc-loc-top-actions { display:flex; gap:.5rem; margin-left:auto }
.mc-loc-help { padding-bottom:1rem; font-size:.875rem; color:var(--muted-text, #888) }
.mc-loc-map { height:360px; width:100%; border:1px solid rgba(128,128,128,.3); border-radius:6px; background:#dfe3ea; margin-bottom:1rem }
.mc-loc-search { display:flex; gap:.5rem; margin-bottom:1rem }
.mc-loc-search input { flex:1; min-width:0; box-sizing:border-box }
.mc-loc-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.75rem 1rem; margin-bottom:1rem }
.mc-loc-field { display:flex; flex-direction:column; gap:.25rem; font-size:.8125rem; color:var(--muted-text, #888) }
.mc-loc-field input { width:100%; box-sizing:border-box; min-width:0 }
.mc-loc-note { margin-top:1.25rem; font-size:.8125rem; line-height:1.7; color:var(--muted-text, #888) }
.mc-loc-note ul { margin:.25rem 0 0; padding-left:1.25rem }
.mc-loc-fallback { display:none; padding:.75rem 1rem; border-radius:6px; background:rgba(217,130,43,.12); color:#b36a18; margin-bottom:1rem; font-size:.875rem }
@media (max-width:600px) {
  .mc-loc-map { height:300px }
  .mc-loc-grid { grid-template-columns:1fr }
  .mc-loc-search { flex-wrap:wrap }
  .mc-loc-search input { flex-basis:100% }
}
`;

function restoreLuciL() {
	if (LUCI_L !== undefined)
		window.L = LUCI_L;
	else
		delete window.L;
}

function getLeaflet() {
	const candidate = window.__mitmcapLeaflet;
	return candidate && typeof candidate.map === 'function' ? candidate : null;
}

function loadStyle() {
	if (document.querySelector('link[data-mitmcap-leaflet]'))
		return Promise.resolve();
	return new Promise((resolve, reject) => {
		const link = document.createElement('link');
		link.rel = 'stylesheet';
		link.href = LEAFLET_CSS;
		link.integrity = 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=';
		link.crossOrigin = 'anonymous';
		link.dataset.mitmcapLeaflet = '1';
		link.onload = resolve;
		link.onerror = () => reject(new Error('Leaflet CSS load failed'));
		document.head.appendChild(link);
	});
}

function loadScript() {
	const existing = getLeaflet();
	if (existing)
		return Promise.resolve(existing);
	const existingScript = document.querySelector('script[data-mitmcap-leaflet]');
	if (existingScript) {
		return new Promise((resolve, reject) => {
			const done = () => {
				const leaflet = getLeaflet();
				restoreLuciL();
				if (leaflet)
					resolve(leaflet);
				else
					reject(new Error('Leaflet JS did not initialize'));
			};
			if (existingScript.dataset.loaded === '1') {
				done();
				return;
			}
			existingScript.addEventListener('load', done, { once: true });
			existingScript.addEventListener('error', () => {
				restoreLuciL();
				reject(new Error('Leaflet JS load failed'));
			}, { once: true });
		});
	}
	return new Promise((resolve, reject) => {
		const script = document.createElement('script');
		script.src = LEAFLET_JS;
		script.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=';
		script.crossOrigin = 'anonymous';
		script.async = true;
		script.dataset.mitmcapLeaflet = '1';
		script.onload = () => {
			// Leaflet's UMD wrapper assigns window.L, overwriting LuCI's L object.
			const leaflet = window.L && typeof window.L.map === 'function' ? window.L : null;
			restoreLuciL();
			if (!leaflet) {
				reject(new Error('Leaflet JS did not initialize'));
				return;
			}
			window.__mitmcapLeaflet = leaflet;
			script.dataset.loaded = '1';
			resolve(leaflet);
		};
		script.onerror = () => {
			restoreLuciL();
			reject(new Error('Leaflet JS load failed'));
		};
		document.body.appendChild(script);
	});
}

function parseNum(value) {
	const raw = String(value == null ? '' : value).trim().replace(',', '.');
	if (!raw)
		return NaN;
	return Number(raw);
}

function finite(value) {
	return typeof value === 'number' && Number.isFinite(value);
}

function parseJson(raw) {
	try { return raw ? JSON.parse(raw) : {}; } catch (e) { return {}; }
}

const ROAD_ABBR = {
	street: 'St', road: 'Rd', avenue: 'Ave', boulevard: 'Blvd',
	drive: 'Dr', lane: 'Ln', court: 'Ct', place: 'Pl',
	terrace: 'Ter', parkway: 'Pkwy', highway: 'Hwy', circle: 'Cir',
	trail: 'Trl', square: 'Sq', north: 'N', south: 'S',
	east: 'E', west: 'W', northeast: 'NE', northwest: 'NW',
	southeast: 'SE', southwest: 'SW'
};

function shortenRoad(road) {
	return String(road).split(/\s+/).map(word => ROAD_ABBR[word.toLowerCase()] || word).join(' ');
}

function stateShort(addr) {
	const code = (addr.country_code || '').toLowerCase();
	const iso = addr['ISO3166-2-lvl4'] || '';
	if ((code === 'us' || code === 'ca' || code === 'au') && iso.indexOf('-') >= 0)
		return iso.split('-').pop();
	return addr.state || '';
}

function countryShort(addr) {
	const code = (addr.country_code || '').toLowerCase();
	if (code === 'us')
		return 'USA';
	if (code === 'gb')
		return 'UK';
	return addr.country || (code ? code.toUpperCase() : '');
}

function formatNominatimAddress(data) {
	const addr = data && data.address;
	if (!addr)
		return data && data.display_name ? String(data.display_name) : '';
	const street = [ addr.house_number, addr.road ? shortenRoad(addr.road) : '' ].filter(Boolean).join(' ');
	const city = addr.city || addr.town || addr.village || addr.municipality || addr.hamlet || addr.suburb || '';
	const state = stateShort(addr);
	const postcode = addr.postcode || '';
	const country = countryShort(addr);
	const code = (addr.country_code || '').toLowerCase();
	let parts;
	if (code === 'us') {
		parts = [ street, city, [ state, postcode ].filter(Boolean).join(' '), country ];
	} else {
		parts = [ street, city, state, postcode, country ];
	}
	parts = parts.map(part => String(part || '').trim()).filter(Boolean);
	return parts.length ? parts.join(', ') : (data.display_name ? String(data.display_name) : '');
}

return view.extend({
	load() {
		return Promise.all([ uci.load('mitmcap'), callStatus().catch(() => null) ]);
	},

	notify(text, level) {
		ui.addNotification(null, E('p', {}, [ text ]), level || 'info');
	},

	cancelDetailLookup() {
		if (this.detailTimer) {
			window.clearTimeout(this.detailTimer);
			this.detailTimer = null;
		}
		this.detailSeq = (this.detailSeq || 0) + 1;
	},

	setAddress(address) {
		if (!this.searchInput)
			return;
		this.searchInput.value = address || '';
		this.searchInput.placeholder = this.searchPlaceholder || _('Search a place, e.g. Shenzhen Bay Park');
	},

	clearDetail() {
		this.cancelDetailLookup();
		this.setAddress('');
	},

	reverseDetail(lat, lon) {
		if (!finite(lat) || !finite(lon))
			return;
		this.cancelDetailLookup();
		const seq = this.detailSeq;
		if (this.searchInput) {
			this.searchInput.value = '';
			this.searchInput.placeholder = _('Looking up address…');
		}
		fetch('https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=18&addressdetails=1&accept-language=local&lat=' + encodeURIComponent(lat) + '&lon=' + encodeURIComponent(lon), {
			headers: { Accept: 'application/json' },
			cache: 'no-store'
		}).then(res => {
			if (!res.ok)
				throw new Error('HTTP ' + res.status);
			return res.json();
		}).then(data => {
			if (seq !== this.detailSeq)
				return;
			const name = formatNominatimAddress(data);
			if (this.searchInput) {
				this.searchInput.value = name;
				this.searchInput.placeholder = name ? (this.searchPlaceholder || _('Search a place, e.g. Shenzhen Bay Park')) : _('Could not look up address');
			}
		}).catch(() => {
			if (seq !== this.detailSeq)
				return;
			if (this.searchInput) {
				this.searchInput.value = '';
				this.searchInput.placeholder = _('Could not look up address');
			}
		});
	},

	scheduleDetail() {
		if (this.detailTimer)
			window.clearTimeout(this.detailTimer);
		const pos = this.readInputs();
		if (!pos) {
			this.clearDetail();
			return;
		}
		this.detailTimer = window.setTimeout(() => {
			this.detailTimer = null;
			this.reverseDetail(pos.lat, pos.lon);
		}, 500);
	},

	updateStatus(status) {
		this.status = status || {};
		this.relocEnabled = !!this.status.reloc_enabled;
		const reloc = parseJson(this.status.reloc);
		const active = this.relocEnabled;

		if (this.summaryText)
			this.summaryText.textContent = active ? _('Location rewriting on') : _('Location rewriting off');
		if (this.summary)
			this.summary.className = 'mc-loc-state ' + (active ? 'mc-loc-on' : 'mc-loc-off');
		if (this.toggleButton) {
			this.toggleButton.textContent = active ? _('Turn location off') : _('Turn location on');
			this.toggleButton.className = 'btn cbi-button ' + (active ? 'cbi-button-negative' : 'cbi-button-positive');
		}
		if (this.meta) {
			const items = [];
			if (active && reloc.target)
				items.push(_('Target: %s, %s').format(reloc.target.latitude, reloc.target.longitude));
			if (active && reloc.rewrites != null)
				items.push(_('Rewritten %d times').format(reloc.rewrites));
			if (this.status.configured && !this.status.running)
				items.push(_('Capture service is not running'));
			this.meta.textContent = items.join(' · ');
		}
	},

	refreshStatus() {
		return callStatus().then(status => this.updateStatus(status)).catch(() => {});
	},

	currentSettings() {
		const pos = this.readInputs();
		if (!pos)
			return null;
		return {
			lat: pos.lat,
			lon: pos.lon,
			acc: Math.max(1, Math.round(parseNum(this.accInput.value) || 25)),
			radius: Math.max(0, parseNum(this.radiusInput.value) || 0)
		};
	},

	applyLocation(enable, updated) {
		if (this.busy)
			return;
		const settings = enable ? this.currentSettings() : {
			acc: Math.max(1, Math.round(parseNum(this.accInput.value) || 25)),
			radius: 0
		};
		if (enable && !settings) {
			ui.addNotification(null, E('p', {}, [ _('Select a valid location first') ]), 'danger');
			return;
		}
		this.busy = true;
		if (this.toggleButton)
			this.toggleButton.disabled = true;
		const args = enable
			? [ true, settings.lat.toFixed(6), settings.lon.toFixed(6), settings.acc, settings.radius ]
			: [ false, '', '', settings.acc, 0 ];
		return callRelocSet(...args).then(res => {
			if (!res || !res.ok) {
				const msg = res && res.message ? messages.translate(res.message) : _('Request failed');
				ui.addNotification(null, E('p', {}, [ msg ]), 'danger');
				return;
			}
			if (enable) {
				this.latInput.value = settings.lat.toFixed(6);
				this.lonInput.value = settings.lon.toFixed(6);
				this.accInput.value = String(settings.acc);
				this.radiusInput.value = String(settings.radius);
				if (!updated)
					ui.addNotification(null, E('p', {}, [ _('Location rewriting on') ]), 'info');
			} else {
				this.latInput.value = '';
				this.lonInput.value = '';
				this.radiusInput.value = '0';
				this.clearMarker();
				this.clearDetail();
				ui.addNotification(null, E('p', {}, [ _('Location rewriting off') ]), 'info');
			}
			return this.refreshStatus();
		}).catch(err => {
			const detail = err && err.message ? err.message : String(err);
			this.notify(_(enable ? 'Failed to turn location on: %s' : 'Failed to turn location off: %s').format(detail), 'danger');
		}).then(() => {
			this.busy = false;
			if (this.toggleButton)
				this.toggleButton.disabled = false;
		});
	},

	toggleReloc() {
		if (this.busy)
			return;
		return this.applyLocation(!this.relocEnabled, false);
	},

	syncIfEnabled() {
		if (!this.relocEnabled || this.busy)
			return;
		return this.applyLocation(true, true);
	},

	setInputs(lat, lon) {
		if (!finite(lat) || !finite(lon))
			return;
		lat = Math.max(-90, Math.min(90, lat));
		lon = Math.max(-180, Math.min(180, lon));
		this.latInput.value = lat.toFixed(6);
		this.lonInput.value = lon.toFixed(6);
	},

	readInputs() {
		const lat = parseNum(this.latInput.value);
		const lon = parseNum(this.lonInput.value);
		if (!finite(lat) || !finite(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180)
			return null;
		return { lat, lon };
	},

	updateMarker(moveView) {
		if (!this.map || !this.leaflet)
			return;
		const pos = this.readInputs();
		if (!pos)
			return;
		if (!this.marker) {
			this.marker = this.leaflet.marker([pos.lat, pos.lon], { draggable: true }).addTo(this.map);
			this.marker.on('dragend', () => {
				const p = this.marker.getLatLng();
				this.setInputs(p.lat, p.lng);
			});
		} else {
			this.marker.setLatLng([pos.lat, pos.lon]);
		}
		if (moveView)
			this.map.setView([pos.lat, pos.lon], Math.max(this.map.getZoom(), 14));
	},

	clearMarker() {
		if (this.map && this.marker) {
			this.map.removeLayer(this.marker);
			this.marker = null;
		}
	},

	loadLeaflet() {
		if (this.leaflet)
			return Promise.resolve(this.leaflet);
		if (!this.leafletPromise) {
			this.leafletPromise = Promise.all([ loadStyle(), loadScript() ]).then(res => {
				this.leaflet = res[1];
				return this.leaflet;
			}).catch(err => {
				this.leafletPromise = null;
				throw err;
			});
		}
		return this.leafletPromise;
	},

	initMap(attempt) {
		attempt = attempt || 0;
		if (!this.mapEl)
			return;
		if (!this.mapEl.isConnected) {
			if (attempt < 20)
				window.setTimeout(() => this.initMap(attempt + 1), 100);
			return;
		}
		this.loadLeaflet().then(leaflet => {
			if (!leaflet || !this.mapEl.isConnected)
				return;
			const pos = this.readInputs();
			const center = pos ? [pos.lat, pos.lon] : [DEFAULT_LAT, DEFAULT_LON];
			this.map = leaflet.map(this.mapEl, { zoomControl: true, attributionControl: true }).setView(center, pos ? 14 : 12);
			const tiles = leaflet.tileLayer('https://{s}.google.com/vt/lyrs=m&hl=zh-CN&x={x}&y={y}&z={z}', {
				subdomains: [ 'mt0', 'mt1', 'mt2', 'mt3' ],
				maxZoom: 20,
				attribution: '© Google'
			});
			let tileErrors = 0;
			tiles.on('tileerror', () => {
				tileErrors++;
				if (tileErrors === 3)
					this.notify(_('Google map tiles failed to load; you can still enter latitude and longitude below.'), 'warning');
			});
			tiles.addTo(this.map);
			this.map.on('click', ev => {
				this.setInputs(ev.latlng.lat, ev.latlng.lng);
				this.updateMarker(false);
				this.reverseDetail(ev.latlng.lat, ev.latlng.lng);
				if (this.relocEnabled)
					this.syncIfEnabled();
			});
			if (pos)
				this.updateMarker(false);
			window.setTimeout(() => { if (this.map) this.map.invalidateSize(); }, 100);
		}).catch(() => {
			if (this.mapEl)
				this.mapEl.style.display = 'none';
			if (this.fallbackEl)
				this.fallbackEl.style.display = '';
			this.notify(_('Map failed to load; you can still enter latitude and longitude below.'), 'warning');
		});
	},

	searchPlace() {
		const query = this.searchInput.value.trim();
		this.cancelDetailLookup();
		this.searchInput.placeholder = this.searchPlaceholder || _('Search a place, e.g. Shenzhen Bay Park');
		if (!query) {
			this.notify(_('Enter a place to search.'), 'warning');
			return;
		}
		if (this.searching)
			return;
		this.searching = true;
		this.searchBtn.disabled = true;
		this.searchBtn.textContent = _('Searching…');
		fetch('https://nominatim.openstreetmap.org/search?format=json&limit=1&addressdetails=1&accept-language=local&q=' + encodeURIComponent(query), {
			headers: { Accept: 'application/json' },
			cache: 'no-store'
		}).then(res => {
			if (!res.ok)
				throw new Error('HTTP ' + res.status);
			return res.json();
		}).then(results => {
			if (!Array.isArray(results) || !results.length) {
				this.notify(_('Location not found: %s').format(query), 'warning');
				return;
			}
			const item = results[0];
			const lat = Number(item.lat);
			const lon = Number(item.lon);
			if (!finite(lat) || !finite(lon)) {
				this.notify(_('Search result has no valid coordinates.'), 'warning');
				return;
			}
			this.setInputs(lat, lon);
			this.updateMarker(false);
			if (this.map)
				this.map.setView([ lat, lon ], 15);
			const label = formatNominatimAddress(item) || String(item.display_name || query);
			this.setAddress(label);
			if (this.relocEnabled)
				this.syncIfEnabled();
		}).catch(() => {
			this.notify(_('Search failed; check the network or enter coordinates manually.'), 'danger');
		}).then(() => {
			this.searching = false;
			this.searchBtn.disabled = false;
			this.searchBtn.textContent = _('Search');
		});
	},

	render(data) {
		const status = Array.isArray(data) ? data[1] : data;
		const lat = String(uci.get('mitmcap', 'reloc', 'latitude') ?? '');
		const lon = String(uci.get('mitmcap', 'reloc', 'longitude') ?? '');
		const acc = String(uci.get('mitmcap', 'reloc', 'accuracy') ?? '25');
		const radius = String(uci.get('mitmcap', 'reloc', 'random_radius') ?? '0');
		const enabled = uci.get('mitmcap', 'reloc', 'enabled') === '1';
		this.relocEnabled = status && typeof status.reloc_enabled === 'boolean' ? status.reloc_enabled : enabled;

		this.summaryText = E('span', {}, [ _('Location rewriting off') ]);
		this.summary = E('div', { class: 'mc-loc-state mc-loc-off' }, [
			E('span', { class: 'mc-loc-dot' }), this.summaryText
		]);
		this.meta = E('div', { class: 'mc-loc-meta' });
		this.toggleButton = E('button', {
			type: 'button', class: 'btn cbi-button cbi-button-positive', click: () => this.toggleReloc()
		}, [ _('Turn location on') ]);

		this.mapEl = E('div', { class: 'mc-loc-map' });
		this.fallbackEl = E('div', { class: 'mc-loc-fallback' }, [ _('Map failed to load; you can still enter latitude and longitude below.') ]);
		this.searchPlaceholder = _('Search a place, e.g. Shenzhen Bay Park');
		this.searchInput = E('input', {
			type: 'search', class: 'cbi-input-text', placeholder: this.searchPlaceholder, autocomplete: 'off'
		});
		this.searchBtn = E('button', {
			type: 'button', class: 'btn cbi-button cbi-button-action', click: () => this.searchPlace()
		}, [ _('Search') ]);
		this.searchInput.addEventListener('keydown', ev => {
			if (ev.key === 'Enter') {
				ev.preventDefault();
				this.searchPlace();
			}
		});
		this.searchInput.addEventListener('input', () => {
			this.cancelDetailLookup();
			this.searchInput.placeholder = this.searchPlaceholder;
		});

		const field = (title, input, help) => E('label', { class: 'mc-loc-field' }, [
			E('span', {}, [ title ]),
			input,
			help ? E('span', {}, [ help ]) : ''
		]);

		this.latInput = E('input', {
			type: 'text', class: 'cbi-input-text', value: lat, placeholder: '22.544577', inputmode: 'decimal'
		});
		this.lonInput = E('input', {
			type: 'text', class: 'cbi-input-text', value: lon, placeholder: '113.941140', inputmode: 'decimal'
		});
		this.accInput = E('input', {
			type: 'number', class: 'cbi-input-text', value: acc, min: '1', step: '1'
		});
		this.radiusInput = E('input', {
			type: 'number', class: 'cbi-input-text', value: radius, min: '0', step: '1'
		});
		this.detailSeq = 0;
		this.detailTimer = null;
		this.latInput.addEventListener('input', () => { this.updateMarker(false); this.scheduleDetail(); });
		this.lonInput.addEventListener('input', () => { this.updateMarker(false); this.scheduleDetail(); });
		this.latInput.addEventListener('change', () => { this.updateMarker(false); if (this.relocEnabled) this.syncIfEnabled(); });
		this.lonInput.addEventListener('change', () => { this.updateMarker(false); if (this.relocEnabled) this.syncIfEnabled(); });
		this.accInput.addEventListener('change', () => { if (this.relocEnabled) this.syncIfEnabled(); });
		this.radiusInput.addEventListener('change', () => { if (this.relocEnabled) this.syncIfEnabled(); });
		this.busy = false;

		const root = E('div', { class: 'cbi-map mc-loc-root' }, [
			E('style', {}, [ CSS ]),
			E('div', { class: 'mc-loc-top' }, [
				this.summary,
				this.meta,
				E('div', { class: 'mc-loc-top-actions' }, [ this.toggleButton ])
			]),
			E('div', { class: 'mc-loc-help' }, [
				_('Pick a point on the map or enter latitude/longitude, then click "Turn location on" at the top right. Turning it off clears the coordinates and disables rewriting. Map tiles use Google Maps; place search uses OpenStreetMap Nominatim.')
			]),
			this.fallbackEl,
			this.mapEl,
			E('div', { class: 'mc-loc-search' }, [ this.searchInput, this.searchBtn ]),
			E('div', { class: 'mc-loc-grid' }, [
				field(_('Latitude'), this.latInput, 'WGS84'),
				field(_('Longitude'), this.lonInput, 'WGS84'),
				field(_('Accuracy (meters)'), this.accInput),
				field(_('Offset radius (meters)'), this.radiusInput, _('0 disables offsetting'))
			]),
			E('div', { class: 'mc-loc-note' }, [
				E('ul', {}, [
					E('li', {}, [ _('After clicking "Turn location on", make sure capture is enabled on the Capture page; connect the iPhone to the capture WiFi and refresh location.') ]),
					E('li', {}, [ _('Only Apple Wi-Fi / cell network location is changed; GPS hardware location is unaffected.') ]),
					E('li', {}, [ _('Turning location off clears the coordinates, disables rewriting and restores real location.') ])
				])
			])
		]);

		this.updateStatus(status || {
			reloc_enabled: enabled,
			configured: true,
			running: false,
			reloc: ''
		});
		const initPos = this.readInputs();
		if (initPos)
			this.reverseDetail(initPos.lat, initPos.lon);
		else
			this.clearDetail();
		poll.add(() => this.refreshStatus(), 3);
		window.requestAnimationFrame(() => this.initMap());
		return root;
	}
});
