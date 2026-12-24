'use strict';
'require baseclass';

// Backend scripts always output English, which is translated when the page displays it. Messages with parameters are listed here; %s marks the parameter position.
const TEMPLATES = [
	'Radio not found: %s',
	'Wireless interface not found: %s',
	'Another WiFi already uses this name: %s',
	'Subnet already in use: %s',
	'Unapplied changes exist, apply or revert them first: %s',
	'Ignoring invalid port: %s',
	'Interface not ready, retrying later: %s',
	'mitmweb exited (code %s), traffic now passes through uncaptured',
	'Save directory is missing or not writable by user mitmcap, not saving: %s'
].map(id => [ id, new RegExp('^' + id.split('%s').map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(.+)') + '$') ]);

return baseclass.extend({
	translate(message) {
		for (const [ id, pattern ] of TEMPLATES) {
			const match = message.match(pattern);
			if (match)
				return _(id).format(match[1]);
		}
		return _(message);
	},

	wifiState(status) {
		return {
			on: { label: _('WiFi is on'), class: 'mc-on' },
			starting: { label: _('WiFi is starting'), class: 'mc-wait' }
		}[status.wifi] || { label: _('WiFi is off'), class: 'mc-off' };
	}
});
