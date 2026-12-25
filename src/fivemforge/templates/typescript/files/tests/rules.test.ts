import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { RateLimit } from '../src/server/guard.ts';

test('the limit fills up again with time', () => {
  const limit = new RateLimit(1, 2);
  assert.deepEqual([1, 2, 3].map(() => limit.allow(7, 0)), [true, true, false]);
  assert.equal(limit.allow(8, 0), true);
  assert.equal(limit.allow(7, 1000), true);
  assert.equal(limit.allow(7, 1000), false);
});

test('every language has every text with the same values', () => {
  const folder = join(import.meta.dirname, '../locales');
  const read = (file: string): Record<string, string> => JSON.parse(readFileSync(join(folder, file), 'utf8'));
  const english = read('en.json');
  for (const file of readdirSync(folder)) {
    const other = read(file);
    assert.deepEqual(Object.keys(other).sort(), Object.keys(english).sort(), file);
    for (const [key, text] of Object.entries(english)) {
      assert.equal(other[key]?.split('%s').length, text.split('%s').length, `${file}: ${key}`);
    }
  }
});
