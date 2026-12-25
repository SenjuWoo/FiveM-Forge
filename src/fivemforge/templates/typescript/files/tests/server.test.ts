import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { FxServer } from './fxserver.ts';

const HOST = 1;
const GUEST = 2;
let server: FxServer;

beforeEach(() => {
  server = new FxServer({ 'config.json': '{"command":"meet","inviteSeconds":30,"blipSeconds":60}' });
  server.join(HOST, 'Host', [100, 200, 30]);
  server.join(GUEST, 'Guest');
});

test('the guest gets the place after accepting, and only once', () => {
  server.command(HOST, 'meet', '2');
  assert.deepEqual(server.got(GUEST, 'invite'), [[HOST, 'Host', 30]]);
  assert.deepEqual(server.got(GUEST, 'meet'), []);

  server.receive(GUEST, 'accept', HOST);
  server.receive(GUEST, 'accept', HOST);
  assert.deepEqual(server.got(GUEST, 'meet'), [[100, 200, 30, 'Host', 60]]);
  assert.deepEqual(server.got(HOST, 'notice'), [['sent'], ['coming', 'Guest']]);
});

test('nobody gets a place without being asked', () => {
  for (const value of [HOST, '1', 1.5, -1, NaN, Infinity, 2 ** 53, null, undefined, {}, [], true]) {
    server.now += 5000;
    server.receive(GUEST, 'accept', value);
  }
  assert.deepEqual(server.got(GUEST, 'meet'), []);

  server.now += 5000;
  server.command(HOST, 'meet', '2');
  server.join(3, 'Listener');
  server.receive(3, 'accept', HOST);
  assert.deepEqual(server.got(3, 'meet'), []);
});

test('a request ends after its time and when somebody leaves', () => {
  server.command(HOST, 'meet', '2');
  server.now += 30001;
  server.receive(GUEST, 'accept', HOST);

  server.command(HOST, 'meet', '2');
  server.drop(HOST);
  server.join(HOST, 'Somebody else');
  server.receive(GUEST, 'accept', HOST);
  assert.deepEqual(server.got(GUEST, 'meet'), []);
});

test('the command refuses nonsense and floods', () => {
  for (const args of [[], ['1'], ['99'], ['abc'], ['2.5']]) {
    server.now += 5000;
    server.command(HOST, 'meet', ...args);
  }
  assert.deepEqual(server.got(HOST, 'notice'), Array(5).fill(['nobody']));

  server.now += 60000;
  for (let i = 0; i < 40; i++) server.command(HOST, 'meet', '2');
  assert.equal(server.got(GUEST, 'invite').length, 1);
  assert.deepEqual(server.got(HOST, 'notice').at(-1), ['slow_down']);
  server.command(0, 'meet', '2');
});

test('a mistake in config.json stops the start with its name', () => {
  assert.throws(() => new FxServer({ 'config.json': '{"command":"meet","inviteSeconds":"30","blipSeconds":60}' }), /inviteSeconds/);
  assert.throws(() => new FxServer({ 'config.json': '{"command":"Meet me"}' }), /command/);
});
