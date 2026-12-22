// A translated text with {0} needs a translator that passes the values on.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', 'siraj_research');
const files = fs.readdirSync(root, { recursive: true })
	.filter(name => name.endsWith('.js') && !/vendor|node_modules|[/\\]dist[/\\]/.test(name));

test('no text shows its placeholders to the user', () => {
	const broken = files.filter(name => {
		const source = fs.readFileSync(path.join(root, name), 'utf8');
		return /const t = \w+ =>/.test(source) && /[^\w.]t\((['`"])[^'`"]*\{\d\}[^'`"]*\1\s*,/.test(source);
	});
	assert.deepEqual(broken, []);
});
