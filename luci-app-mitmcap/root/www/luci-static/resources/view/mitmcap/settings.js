'use strict';
'require view';
'require form';
'require rpc';
'require ui';
'require dom';
'require poll';
'require mitmcap.messages as messages';

const callStatus = rpc.declare({ object: 'mitmcap', method: 'status' });
const callWifiGet = rpc.declare({ object: 'mitmcap', method: 'wifi_get' });
const callWifiSet = rpc.declare({ object: 'mitmcap', method: 'wifi_set', params: [ 'ssid', 'key', 'radio' ] });
const callWifiEnable = rpc.declare({ object: 'mitmcap', method: 'set_wifi_enabled', params: [ 'enabled' ] });
const callLog = rpc.declare({ object: 'mitmcap', method: 'log', expect: { log: '' } });

const BANDS = { '2g': '2.4 GHz', '5g': '5 GHz', '6g': '6 GHz' };

const CSS = `
.mc-state { display:flex; align-items:center; gap:.5rem; flex:none }
.mc-dot { width:.5rem; height:.5rem; border-radius:50%; background:currentColor }
.mc-on .mc-dot { color:#2a9d5c } .mc-wait .mc-dot { color:#d9822b } .mc-off .mc-dot { color:#888 }
.mc-key { position:relative; display:inline-block; box-sizing:border-box; max-width:100%;
	width:var(--form-control-width, auto); min-width:min(100%, var(--form-control-min-width, 16rem)) }
.mc-key input { box-sizing:border-box; width:100% !important; min-width:0 !important; padding-right:2.75rem }
.mc-eye { position:absolute; top:0; right:0; bottom:0; width:2.75rem; height:auto; min-width:0; margin:0; padding:0; border:0;
	background:none; box-shadow:none; color:var(--muted-text, #888); cursor:pointer }
.mc-eye::before { content:''; position:absolute; inset:0; margin:auto; width:1.25rem; height:1.25rem; background:currentColor;
	-webkit-mask:var(--mc-icon) center/contain no-repeat; mask:var(--mc-icon) center/contain no-repeat;
	--mc-icon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z'/%3E%3Ccircle cx='12' cy='12' r='3'/%3E%3C/svg%3E") }
.mc-eye.mc-shown::before { --mc-icon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z'/%3E%3Ccircle cx='12' cy='12' r='3'/%3E%3Cpath d='M3 3l18 18'/%3E%3C/svg%3E") }
.mc-foot { display:flex; justify-content:flex-end; padding:.25rem var(--section-inset, 1.25rem) 1.25rem }
.mc-head { display:flex; align-items:center; justify-content:space-between; gap:.75rem; padding-right:var(--section-inset, 1.25rem) }
.mc-head h3 { flex:1; background:none; box-shadow:none }
.mc-head-actions { display:flex; align-items:center; gap:.75rem; flex:none }
.mc-log { margin:0 var(--section-inset, 1.25rem) 1.25rem; padding:.5rem 0; max-height:20rem; overflow:auto;
	border-radius:var(--radius-control, 6px); background:rgba(127,127,127,.08); font-size:.8125rem; line-height:1.6 }
.mc-row { display:flex; gap:1rem; padding:.2rem 1rem }
.mc-row time { flex:none; color:var(--muted-text, #888); font-variant-numeric:tabular-nums }
.mc-row span { min-width:0; overflow-wrap:anywhere }
.mc-bad span { color:#d9622b }
.mc-none { padding:1.5rem 1rem; text-align:center; color:var(--muted-text, #888) }
`;

const MONTHS = { Jan: 1, Feb: 2, Mar: 3, Apr: 4, May: 5, Jun: 6, Jul: 7, Aug: 8, Sep: 9, Oct: 10, Nov: 11, Dec: 12 };

// "Wed Dec 23 13:18:54 2026 daemon.warn mitmcap: message" -> time, level, message
function parseLog(line) {
	const m = line.match(/^\w+ (\w+) +(\d+) (\d\d:\d\d:\d\d) \d+ \w+\.(\w+) [^ ]+: (.*)$/);
	if (!m)
		return { time: '', bad: false, message: line };
	return {
		time: '%02d-%02d %s'.format(MONTHS[m[1]] || 0, m[2], m[3]),
		bad: /^(warn|err|crit|alert|emerg)/.test(m[4]),
		message: messages.translate(m[5].replace(/^\[[\d:.]+\]\s*/, ''))
	};
}

function field(title, input, help) {
	return E('div', { class: 'cbi-value' }, [
		E('label', { class: 'cbi-value-title' }, [ title ]),
		E('div', { class: 'cbi-value-field' }, [
			input,
			help ? E('div', { class: 'cbi-value-description' }, [ help ]) : ''
		])
	]);
}

return view.extend({
	load() {
		return Promise.all([ callWifiGet(), callStatus() ]);
	},

	notify(message, type) {
		ui.addNotification(null, E('p', {}, [ message ]), type);
	},

	waitSetup(tries) {
		return new Promise(resolve => window.setTimeout(resolve, 2000))
			.then(() => callStatus().catch(() => null)) // Requests may fail briefly while the network reloads
			.then(status => {
				if (status && status.setup === 'ok')
					return this.notify(status.wifi === 'off'
						? _('WiFi settings saved. The WiFi is currently turned off.')
						: _('WiFi settings applied. The radio may need up to a minute to start.'), 'info');
				if (status && status.setup.startsWith('error:'))
					return this.notify(_('Failed to apply settings: %s').format(messages.translate(status.setup.slice(6).trim())), 'danger');
				if (tries <= 0)
					return this.notify(_('The changes have not finished applying. Check the log below.'), 'warning');
				return this.waitSetup(tries - 1);
			});
	},

	saveWifi() {
		return callWifiSet(this.ssid.value, this.key.value, this.radio.value).then(res => {
			if (!res.ok)
				return this.notify(messages.translate(res.message), 'danger');
			return this.waitSetup(30);
		});
	},

	toggleWifi() {
		if (this.toggling)
			return;
		const disable = this.status && this.status.wifi !== 'off';
		this.toggling = true;
		this.wifiButton.disabled = true;
		return callWifiEnable(disable ? 0 : 1).then(res => {
			if (!res.ok)
				return this.notify(messages.translate(res.message), 'danger');
			return callStatus().then(status => this.updateWifi(status));
		}).catch(() => this.notify(_('Request failed'), 'danger'))
			.finally(() => {
				this.toggling = false;
				this.wifiButton.disabled = false;
			});
	},

	refreshLog() {
		return callLog().then(log => {
			const rows = log.split('\n').filter(line => line).map(parseLog).reverse();
			dom.content(this.log, rows.length
				? rows.map(r => E('div', { class: 'mc-row' + (r.bad ? ' mc-bad' : '') },
					[ E('time', {}, [ r.time ]), E('span', {}, [ r.message ]) ]))
				: [ E('div', { class: 'mc-none' }, [ _('No log entries') ]) ]);
		});
	},

	updateWifi(status) {
		this.status = status;
		const state = messages.wifiState(status);
		const parts = [ state.label ];
		if (status.wifi === 'on')
			parts.push(_('Connected devices: %d').format(status.clients));
		this.wifiState.className = 'mc-state ' + state.class;
		this.wifiState.style.display = status.configured ? '' : 'none';
		dom.content(this.wifiState, [ E('span', { class: 'mc-dot' }), E('span', {}, [ parts.join(' · ') ]) ]);
		if (this.wifiButton) {
			const wifiOn = status.wifi !== 'off';
			this.wifiButton.textContent = wifiOn ? _('Turn WiFi off') : _('Turn WiFi on');
			this.wifiButton.className = 'btn cbi-button ' + (wifiOn ? 'cbi-button-negative' : 'cbi-button-positive');
			this.wifiButton.style.display = status.configured ? '' : 'none';
			this.wifiButton.disabled = this.toggling || status.setup === 'running';
		}
	},

	showKey(eye, visible) {
		this.key.type = visible ? 'text' : 'password';
		eye.classList.toggle('mc-shown', visible);
		eye.title = visible ? _('Hide WiFi password') : _('Show WiFi password');
		eye.setAttribute('aria-label', eye.title);
	},

	renderWifi(wifi, status) {
		this.wifiState = E('div', { class: 'mc-state' });
		this.wifiButton = E('button', { type: 'button', class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'toggleWifi') });
		this.updateWifi(status);
		poll.add(() => callStatus().then(status => this.updateWifi(status)), 5);

		this.ssid = E('input', { type: 'text', class: 'cbi-input-text', maxlength: 32, value: wifi.ssid });
		this.key = E('input', {
			type: 'password', class: 'cbi-input-text', maxlength: 63, autocomplete: 'new-password',
			value: wifi.key, placeholder: _('Leave empty for open WiFi (no password)')
		});
		const eye = E('button', { type: 'button', class: 'mc-eye', click: () => this.showKey(eye, this.key.type === 'password') });
		this.showKey(eye, false);
		const preferred = wifi.radio || (wifi.radios.find(r => r.disabled) || wifi.radios[0] || {}).name;
		this.radio = E('select', { class: 'cbi-input-select' }, wifi.radios.map(r =>
			E('option', { value: r.name, selected: r.name === preferred ? '' : null },
				[ r.name === 'u60_2g'
					? _('2.4 GHz (wlan0, dedicated capture AP)')
					: (r.disabled ? _('%s (%s, currently off)') : '%s (%s)').format(BANDS[r.band] || r.band || _('Unknown band'), r.name) ])));

		return E('div', { class: 'cbi-section' }, [
			E('div', { class: 'mc-head' }, [
				E('h3', {}, [ _('Capture WiFi') ]),
				E('div', { class: 'mc-head-actions' }, [ this.wifiState, this.wifiButton ])
			]),
			E('div', { class: 'cbi-section-descr' }, [ _('Devices on this WiFi are captured automatically. It uses its own subnet, isolated from the main network.') ]),
			E('div', { class: 'cbi-section-node' }, [
				field(_('WiFi name'), this.ssid),
				field(_('Password'), E('div', { class: 'mc-key' }, [ this.key, eye ]),
					_('Leave empty to create an open WiFi without password; otherwise 8 to 63 characters.')),
				field(_('WiFi band'), this.radio, _('Saving restarts this radio and briefly disconnects its devices.'))
			]),
			E('div', { class: 'mc-foot' }, [
				E('button', { class: 'btn cbi-button cbi-button-apply', click: ui.createHandlerFn(this, 'saveWifi') },
					[ status.configured ? _('Save WiFi settings') : _('Create WiFi') ])
			])
		]);
	},

	renderLog() {
		this.log = E('div', { class: 'mc-log' }, [ E('div', { class: 'mc-none' }, [ _('Loading…') ]) ]);
		this.refreshLog();
		return E('div', { class: 'cbi-section' }, [
			E('div', { class: 'mc-head' }, [
				E('h3', {}, [ _('Capture log') ]),
				E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'refreshLog') }, [ _('Refresh') ])
			]),
			this.log
		]);
	},

	render([ wifi, status ]) {
		const m = new form.Map('mitmcap');
		const s = m.section(form.NamedSection, 'main', 'mitmcap', _('Capture options'), _('Click “Save & Apply” at the bottom of the page. Changes restart the capture and clear flows held in memory.'));
		let o;

		o = s.option(form.Flag, 'enabled', _('Enable capture'), _('When disabled, the WiFi keeps its internet access but is no longer captured.'));
		o.rmempty = false;

		o = s.option(form.Value, 'ports', _('Ports to capture'), _('Separate with spaces. Ranges are allowed, e.g. 80 443 8000-8999. Leave empty to capture all TCP traffic.'));
		o.placeholder = _('All ports');
		o.validate = (id, value) => {
			if (!value)
				return true;
			return value.trim().split(/[\s,]+/).every(p => {
				const m = p.match(/^(\d{1,5})(?:-(\d{1,5}))?$/);
				return m && +m[1] >= 1 && +(m[2] || m[1]) <= 65535 && +(m[2] || m[1]) >= +m[1];
			}) || _('Invalid port list');
		};

		o = s.option(form.DynamicList, 'ignore_host', _('Hosts not to decrypt'), _('Includes subdomains. These connections are forwarded as is and do not appear in the list.'));
		o.datatype = 'hostname';
		o.placeholder = 'example.com';

		o = s.option(form.Flag, 'auto_passthrough', _('Auto-pass-through failed hosts'), _('After a host fails TLS once (client rejects the certificate or upstream verification fails), pass it through undecrypted and remember it in /etc/mitmcap/auto-passthrough/hosts until the file is cleared.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Value, 'max_flows', _('Maximum flows'), _('The oldest flows are removed beyond this limit, except marked ones.'));
		o.datatype = 'range(50,20000)';
		o.default = '2000';

		o = s.option(form.Value, 'max_mem', _('Flow memory limit (MB)'), _('Counts captured content only. mitmproxy itself needs about 80 MB more.'));
		o.datatype = 'range(8,256)';
		o.default = '64';

		o = s.option(form.Value, 'body_limit', _('Body size limit (MB)'), _('Larger request or response bodies are forwarded but not stored.'));
		o.datatype = 'range(1,32)';
		o.default = '1';

		o = s.option(form.Value, 'save_dir', _('Save to directory'), _('Optional. A directory on a USB drive is recommended; the mitmcap user needs write access. Leave empty to keep flows in memory only.'));
		o.placeholder = '/mnt/sda1/mitmcap';
		o.validate = (id, value) => !value || /^\/(mnt|tmp)\/[^\s]+$/.test(value) || _('Use a directory under /mnt or /tmp to avoid wearing out the internal flash');

		o = s.option(form.Value, 'save_max', _('Total size limit (MB)'), _('The oldest files are deleted beyond this limit.'));
		o.datatype = 'range(16,1048576)';
		o.default = '1024';
		o.depends({ save_dir: '', '!reverse': true });

		const r = m.section(form.NamedSection, 'reloc', 'reloc', _('Apple location rewriting (Reloc)'),
			_('Automatically rewrite Apple network location after devices join the capture WiFi. Only the five Apple location hosts are handled; make sure port 443 is captured and these hosts are not ignored. No proxy or certificate setup is required on the iPhone.'));

		const coord = (raw, min, max) => {
			raw = String(raw ?? '').trim();
			if (!raw)
				return false;
			const n = Number(raw);
			return Number.isFinite(n) && n >= min && n <= max;
		};

		o = r.option(form.Flag, 'enabled', _('Enable location rewriting'),
			_('When enabled, iPhone location requests on the capture WiFi return the coordinates below. Clear the coordinates to restore real location.'));
		o.rmempty = false;
		o.validate = function(section_id, value) {
			if (String(value) !== '1')
				return true;
			const lat = this.section.formvalue(section_id, 'latitude');
			const lon = this.section.formvalue(section_id, 'longitude');
			return (coord(lat, -90, 90) && coord(lon, -180, 180)) || _('Set valid latitude and longitude before enabling');
		};

		o = r.option(form.Value, 'latitude', _('Latitude'),
			_('Range -90 to 90, for example 22.544577. Leave empty to keep the real location.'));
		o.placeholder = '22.544577';
		o.validate = function(section_id, value) {
			const enabled = String(this.section.formvalue(section_id, 'enabled')) === '1';
			if (!String(value ?? '').trim())
				return enabled ? _('Latitude is required when location rewriting is enabled') : true;
			return coord(value, -90, 90) || _('Enter latitude between -90 and 90');
		};

		o = r.option(form.Value, 'longitude', _('Longitude'),
			_('Range -180 to 180, for example 113.94114. Leave empty to keep the real location.'));
		o.placeholder = '113.94114';
		o.validate = function(section_id, value) {
			const enabled = String(this.section.formvalue(section_id, 'enabled')) === '1';
			if (!String(value ?? '').trim())
				return enabled ? _('Longitude is required when location rewriting is enabled') : true;
			return coord(value, -180, 180) || _('Enter longitude between -180 and 180');
		};

		o = r.option(form.Value, 'accuracy', _('Accuracy (meters)'),
			_('Accuracy written to location responses, default 25 m.'));
		o.datatype = 'range(1,100000)';
		o.default = '25';

		o = r.option(form.Value, 'random_radius', _('Offset radius (meters)'),
			_('0 disables offsetting; when greater than 0 each response is randomly offset within this radius.'));
		o.datatype = 'range(0,100000)';
		o.default = '0';

		return m.render().then(node => E('div', { class: 'cbi-map' }, [
			E('style', {}, [ CSS ]),
			this.renderWifi(wifi, status),
			node,
			this.renderLog()
		]));
	}
});
