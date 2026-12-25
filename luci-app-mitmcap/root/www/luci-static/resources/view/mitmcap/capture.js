'use strict';
'require view';
'require rpc';
'require poll';
'require ui';
'require dom';
'require mitmcap.messages as messages';

const callStatus = rpc.declare({ object: 'mitmcap', method: 'status' });
const callToken = rpc.declare({ object: 'mitmcap', method: 'token', expect: { token: '' } });
const callClear = rpc.declare({ object: 'mitmcap', method: 'clear' });
const callEnable = rpc.declare({ object: 'mitmcap', method: 'set_enabled', params: [ 'enabled' ] });
const callWifiEnable = rpc.declare({ object: 'mitmcap', method: 'set_wifi_enabled', params: [ 'enabled' ] });

function parseStats(status) {
	try { return JSON.parse(status.stats) || {}; } catch (e) { return {}; }
}

function parseReloc(status) {
	try { return JSON.parse(status.reloc) || {}; } catch (e) { return {}; }
}

// Pass an array rather than a string: LuCI treats text inside an array as plain text, so captured domains are not interpreted as HTML.
function text(tag, attrs, value) {
	return E(tag, attrs, [ String(value) ]);
}

const CSS = `
.mc-root { display:block !important }
.mc-root > * { margin:0 !important }
.mc-disclaimer { padding-bottom:.5rem; font-size:.875rem }
.mc-bar { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 1rem; padding-bottom:1.5rem }
.mc-state { display:flex; align-items:center; gap:.5rem; font-weight:bold }
.mc-dot { width:.5rem; height:.5rem; border-radius:50%; background:currentColor }
.mc-on .mc-dot { color:#2a9d5c } .mc-wait .mc-dot { color:#d9822b } .mc-off .mc-dot { color:#888 }
.mc-meta { display:flex; flex-wrap:wrap; gap:0 1rem }
.mc-actions { display:flex; gap:.5rem; margin-left:auto }
.mc-pass { margin:-.75rem 0 0; padding-bottom:.75rem; font-size:.8125rem; color:var(--muted-text, #888) }
.mc-pass summary { cursor:pointer }
.mc-pass ul { margin:.5rem 0 0; padding-left:1.25rem; max-height:10rem; overflow:auto }
.mc-frame { display:block; box-sizing:border-box; width:100%; border:1px solid rgba(128,128,128,.3); border-radius:6px; background:#fff }
.mc-empty { padding:4rem 1.25rem; text-align:center }
.mc-empty p { margin:0 0 1rem; padding:0 }
`;

return view.extend({
	handleSave: null,
	handleSaveApply: null,
	handleReset: null,

	load() {
		return callStatus();
	},

	openUrl(status) {
		return callToken().then(token => token
			? 'http://%s:%d/?token=%s'.format(window.location.hostname, status.web_port, encodeURIComponent(token))
			: null);
	},

	toggle(ev) {
		const enable = !this.status.enabled;
		const button = ev.currentTarget;
		button.disabled = true;
		return callEnable(enable).then(() => this.refresh()).finally(() => { button.disabled = false; });
	},

	toggleWifi(ev) {
		const disable = this.status.wifi !== 'off';
		const button = ev.currentTarget;
		button.disabled = true;
		return callWifiEnable(disable ? 0 : 1).then(res => {
			if (!res.ok)
				ui.addNotification(null, text('p', {}, messages.translate(res.message)), 'warning');
			return this.refresh();
		}).catch(() => ui.addNotification(null, text('p', {}, _('Request failed')), 'danger'))
			.finally(() => { button.disabled = false; });
	},

	clear() {
		return callClear().then(res => {
			if (!res.ok)
				ui.addNotification(null, text('p', {}, messages.translate(res.message)), 'warning');
		});
	},

	openWindow() {
		// Open the window synchronously first; opening it after the token arrives would be blocked by the browser.
		const win = window.open('', '_blank');
		return this.openUrl(this.status).then(url => {
			if (url && win)
				win.location.replace(url);
			else if (win)
				win.close();
		});
	},

	fit() {
		if (!this.frame.isConnected)
			return;
		const top = this.frame.getBoundingClientRect().top + window.scrollY;
		this.frame.style.height = Math.max(480, window.innerHeight - top - 24) + 'px';
	},

	showMessage(children) {
		this.frameKey = null;
		this.frame.removeAttribute('src');
		this.frame.style.display = 'none';
		this.message.style.display = '';
		dom.content(this.message, children);
	},

	showFrame() {
		// The old page's login becomes invalid after the process restarts, so reload when the process state changes.
		if (this.frameKey === 'on')
			return Promise.resolve();
		this.frameKey = 'on';
		return this.openUrl(this.status).then(url => {
			if (!url) {
				this.frameKey = null;
				return;
			}
			this.message.style.display = 'none';
			this.frame.style.display = '';
			this.frame.src = url;
			this.fit();
		});
	},

	update(status) {
		this.status = status;
		const stats = parseStats(status);
		const on = status.running && status.capturing;

		let label = _('Stopped'), state = 'mc-off';
		if (on) { label = _('Capturing'); state = 'mc-on'; }
		else if (status.enabled && status.configured) { label = _('Starting'); state = 'mc-wait'; }

		const meta = [];
		if (status.configured)
			meta.push(_('WiFi: %s').format(status.ssid),
				status.wifi === 'on' ? _('Connected devices: %d').format(status.clients) : messages.wifiState(status).label);
		const reloc = parseReloc(status);
		if (on && stats.flows != null) {
			meta.push(_('%d flows').format(stats.flows), _('Memory: %d MB').format(Math.round(stats.rss / 1048576)));
			if (stats.saving)
				meta.push(_('Saving to file'));
		}
		if (on && reloc.enabled)
			meta.push(_('Location rewrite: %d').format(reloc.rewrites || 0));
		dom.content(this.summary, [ E('span', { class: 'mc-dot' }), text('span', {}, label) ]);
		this.summary.className = 'mc-state ' + state;
		dom.content(this.meta, meta.map(item => text('span', {}, item)));

		this.toggleButton.textContent = status.enabled ? _('Stop capture') : _('Start capture');
		this.toggleButton.style.display = status.configured ? '' : 'none';
		const wifiOn = status.wifi !== 'off';
		this.wifiButton.textContent = wifiOn ? _('Turn WiFi off') : _('Turn WiFi on');
		this.wifiButton.className = 'btn cbi-button ' + (wifiOn ? 'cbi-button-negative' : 'cbi-button-positive');
		this.wifiButton.style.display = status.configured ? '' : 'none';
		this.clearButton.disabled = this.openButton.disabled = !on;

		const notes = [];
		if (on && stats.passthrough?.length)
			notes.push(E('details', { class: 'mc-pass' }, [
				text('summary', {}, _('Passed through undecrypted because of certificate pinning: %d').format(stats.passthrough.length)),
				E('ul', {}, stats.passthrough.map(p => text('li', {}, '%s (%s)'.format(p.host, p.client))))
			]));
		const signature = JSON.stringify([ on, stats.passthrough?.map(p => [ p.client, p.host ]) ]);
		if (signature !== this.noteSignature) {
			this.noteSignature = signature;
			dom.content(this.notes, notes);
			this.fit();
		}

		if (!status.configured)
			this.showMessage([
				text('p', {}, _('The capture WiFi has not been created yet.')),
				E('a', { class: 'btn cbi-button cbi-button-action', href: L.url('admin/services/mitmcap/settings') }, [ _('Create it') ])
			]);
		else if (!on)
			this.showMessage([ text('p', {}, status.enabled ? _('Starting, this usually takes 10 to 20 seconds. Traffic passes through uncaptured until then.') : _('Capture is stopped. Traffic on this WiFi passes through uncaptured.')) ]);
		else if (status.wifi === 'off')
			this.showMessage([ text('p', {}, _('The capture WiFi is turned off. Turn it on to capture traffic.')) ]);
		else if (window.location.protocol === 'https:')
			this.showMessage([ text('p', {}, _('This page was opened over HTTPS, so the browser blocks the embedded HTTP view. Use “Open in new window”, or access the router over HTTP.')) ]);
		else
			return this.showFrame();
	},

	refresh() {
		return callStatus().then(status => this.update(status));
	},

	render(status) {
		this.summary = E('div', { class: 'mc-state' });
		this.meta = E('div', { class: 'mc-meta' });
		this.wifiButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'toggleWifi') });
		this.toggleButton = E('button', { class: 'btn cbi-button cbi-button-action', click: ui.createHandlerFn(this, 'toggle') });
		this.clearButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'clear') }, [ _('Clear flows') ]);
		this.openButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: () => this.openWindow() }, [ _('Open in new window') ]);
		this.notes = E('div');
		this.message = E('div', { class: 'cbi-section mc-empty' });
		this.frame = E('iframe', { title: _('Captured flows'), class: 'mc-frame', style: 'display:none' });

		const root = E('div', { class: 'mc-root' }, [
			E('style', {}, [ CSS ]),
			text('p', { class: 'mc-disclaimer' },
				_('This project is an exploit for CVE-2026-114015, provided for education and research only. Unauthorized or malicious use is prohibited.')),
			E('div', { class: 'mc-bar' }, [
				this.summary, this.meta,
				E('div', { class: 'mc-actions' }, [ this.wifiButton, this.toggleButton, this.clearButton, this.openButton ])
			]),
			this.notes,
			this.message,
			this.frame
		]);

		window.addEventListener('resize', () => this.fit());
		this.update(status);
		poll.add(() => this.refresh(), 3);
		window.requestAnimationFrame(() => this.fit());
		return root;
	}
});
