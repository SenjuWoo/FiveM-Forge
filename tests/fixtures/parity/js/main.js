// Asks one case after the other and leaves the answers in answers.json: console.log and the server's own lines cut into each other.
const me = GetCurrentResourceName();
const cases = [];
const add = (name, fn) => cases.push([name, fn]);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const show = (v) => {
    if (typeof v === 'function') return '<function>';
    if (typeof v === 'number') return Object.is(v, -0) ? '-0' : String(v);
    if (typeof v === 'bigint') return `${v}n`;
    if (v && v.constructor && v.constructor.name === 'Buffer') return `<${v.length} bytes>`;
    if (Array.isArray(v)) return `[${v.map(show).join(', ')}]`;
    if (v && typeof v === 'object') {
        const kind = v.constructor === Object || !v.constructor ? '' : `${v.constructor.name} `;
        return `${kind}{${Object.keys(v).sort().map((k) => `${k}: ${show(v[k])}`).join(', ')}}`;
    }
    return typeof v === 'string' ? JSON.stringify(v) : String(v);
};
const plain = (text) => String(text).replace(/\^\d/g, '').split('\n')[0];
const attempt = async (fn) => {
    try {
        return show(await fn());
    } catch (e) {
        return `error ${e && e.constructor && e.constructor.name}: ${plain(e && e.message !== undefined ? e.message : e)}`;
    }
};

add('order: micro tasks, ticks and timers', async () => {
    const order = [];
    setTimeout(() => order.push('timeout 0'), 0);
    setImmediate(() => order.push('immediate'));
    process.nextTick(() => order.push('nextTick'));
    Promise.resolve().then(() => order.push('promise'));
    queueMicrotask(() => order.push('microtask'));
    order.push('sync');
    await wait(300);
    return order;
});
add('order: timers by time', async () => {
    const order = [];
    for (const ms of [200, 100, 0]) setTimeout(() => order.push(ms), ms * 5);   // far apart: a busy PC wakes late
    await wait(1500);
    return order;
});
add('timers: what they return and clear', async () => {
    let hit = 0;
    const a = setTimeout(() => { hit += 1; }, 50);
    clearTimeout(a);
    const b = setInterval(() => { hit += 10; if (hit >= 30) clearInterval(b); }, 0);
    await wait(500);
    return [typeof a, hit];
});
add('setTick runs until it is cleared', async () => {
    let n = 0;
    const id = setTick(async () => { n += 1; if (n === 3) clearTick(id); });
    await wait(500);
    return [typeof id, n];
});
for (const name of ['on', 'onNet', 'emit', 'emitNet', 'addEventListener', 'removeEventListener', 'exports', 'setTick', 'clearTick', 'source', 'GlobalState',
    'Entity', 'Player', 'LocalPlayer', 'fetch', 'WebSocket', 'require', 'module', '__dirname', 'getPlayers', 'getPlayerIdentifiers', 'NewStateBag', 'Citizen',
    'RegisterNetEvent', 'RegisterCommand', 'Wait', 'Delay', 'TriggerEvent', 'emitLatentNet', 'addNetEventListener']) {
    add(`global: ${name}`, () => typeof globalThis[name]);
}
add('process', () => [process.version.split('.')[0], typeof process.exit, process.env.PATH !== undefined]);
add('require: a file beside it and node modules', () => [require('./lib/part.js'), typeof require('fs').readFileSync, typeof require('path').join, typeof require('crypto').randomUUID]);
add('require: a missing file', () => require('./nothing.js'));
add('require: a child process', () => typeof require('child_process').execSync);
add('require: worker threads', () => typeof require('worker_threads').Worker);

add('native: yes or no', () => [IsDuplicityVersion(), IsPrincipalAceAllowed('group.nobody', 'x')]);
add('native: nothing found', () => [GetPlayerName('99'), GetResourceMetadata(me, 'nothing', 0), LoadResourceFile(me, 'nothing.txt'), GetConvar('parity:none', 'default'), GetNumPlayerIndices()]);
add('native: null where a text belongs', () => GetResourceState(null));
add('native: undefined where a text belongs', () => GetResourceState(undefined));
add('native: a number where a text belongs', () => GetResourceState(5));
add('native: an unknown name', () => NoSuchNative());
add('native: metadata', () => [GetResourceMetadata(me, 'version', 0)]);
add('native: files', () => [SaveResourceFile(me, 'made.txt', 'text', -1), LoadResourceFile(me, 'made.txt'), SaveResourceFile(me, 'raw.bin', 'a\0b', 3), LoadResourceFile(me, 'raw.bin')]);
add('native: key-value storage', () => {
    SetResourceKvp('parity', 'text');
    SetResourceKvpInt('parity:int', 5);
    SetResourceKvpFloat('parity:float', 1.5);
    return [GetResourceKvpString('parity'), GetResourceKvpInt('parity:int'), GetResourceKvpFloat('parity:float'), GetResourceKvpString('parity:none')];
});
add('native: a float for a whole number', () => { SetResourceKvpInt('parity:cut', 1.9); return GetResourceKvpInt('parity:cut'); });
add('native: a whole number for a float', () => { SetResourceKvpFloat('parity:whole', 5); return GetResourceKvpFloat('parity:whole'); });

add('event: arguments', async () => {
    let got;
    const f = (...a) => { got = a; };
    on('parity:own', f);
    emit('parity:own', 1, 1.5, null, undefined, 'x', [1, 2], { a: undefined, b: null }, true);
    removeEventListener('parity:own', f);
    emit('parity:own', 'again');
    return got;
});
add('event: source of a local one', () => {
    let got;
    on('parity:source', () => { got = [typeof source, source]; });
    emit('parity:source');
    return [got, typeof globalThis.source];
});
add('event: an error does not stop the others', () => {
    const order = [];
    on('parity:error', () => { order.push('first'); throw new Error('expected: js event'); });
    on('parity:error', () => { order.push('second'); });
    emit('parity:error');
    return order;
});
add('event: an async handler that fails', async () => {
    on('parity:async', async () => { await wait(0); throw new Error('expected: js async event'); });
    emit('parity:async');
    await wait(200);
    return 'goes on';
});
const toLua = (...values) => {
    let got;
    const f = (text) => { got = text; };
    on('parity:fromLua', f);
    emit('parity:toLua', ...values);
    removeEventListener('parity:fromLua', f);
    return got;
};
add('to Lua: numbers', () => toLua(1, 1.0, 1.5, 2 ** 40, -1, NaN));
add('to Lua: null, undefined and one after them', () => toLua(null, undefined, 'x'));
add('to Lua: lists and objects', () => toLua([1, null, 3], { a: 1, b: undefined }, [], {}));
add('to Lua: bytes, dates and maps', () => toLua(new Uint8Array([65, 66]), new Date(0), new Map([['a', 1]])));
add('to Lua: a BigInt', () => toLua(5n));
add('event: from Lua to JS', async () => {
    let got;
    on('parity:toJs', (...a) => { got = a; });
    ExecuteCommand('parity_ask_js');
    await wait(100);
    return got;
});

add('export: Lua shows what JS sends', () => exports[me].luaShows(1, 1.5, null, undefined, 'x', [1, 2], { a: 1 }));
add('export: Lua gives several results', () => exports[me].luaMany());
add('export: Lua gives nil first', () => exports[me].luaHole());
add('export: Lua gives nothing', () => exports[me].luaNone());
add('export: types from Lua', () => exports[me].luaTypes());
add('export: a Lua export that waits', async () => { const p = exports[me].luaWaits('v'); return [p instanceof Promise || typeof p.then, await p]; });
add('export: a Lua export that fails', () => exports[me].luaFails());
add('export: a missing one', () => exports[me].nothingHere());
add('export: of a missing resource', () => exports['no-such-resource'].anything());
add('export: Lua calls a JS function', () => exports[me].luaCalls((a, b) => [a + b, 'second'], 1, 2));
add('export: Lua calls an async JS function', () => exports[me].luaCalls(async (a) => { await wait(20); return a * 2; }, 4));

exports('jsArray', () => [1, null, 3]);
exports('jsNothing', () => {});
exports('jsNull', () => null);
exports('jsObject', () => ({ a: 1, b: undefined, c: null, d: [1], e: 1.5, f: 2.0 }));
exports('jsAsync', async (v) => { await wait(20); return v; });
exports('jsThrows', () => { throw new Error('expected: js export'); });
exports('jsRejects', async () => { await wait(20); throw new Error('expected: js async export'); });
for (const name of ['jsArray', 'jsNothing', 'jsNull', 'jsObject']) add(`export: Lua asks ${name}`, () => exports[me].luaAsks(name));
add('export: Lua asks jsAsync', () => exports[me].luaAsks('jsAsync', 'later'));
for (const name of ['jsThrows', 'jsRejects']) {
    add(`export: Lua tries ${name}`, async () => (await exports[me].luaTries(name)).map((x) => (typeof x === 'string' ? x.replace(/\s+/g, ' ').slice(0, 100) : x)));
}

add('error: in a timer', async () => { setTimeout(() => { throw new Error('expected: js timer'); }, 0); await wait(100); return 'goes on'; });
add('error: in a tick', async () => { const id = setTick(() => { clearTick(id); throw new Error('expected: js tick'); }); await wait(100); return 'goes on'; });
add('error: a promise nobody catches', async () => { Promise.reject(new Error('expected: js rejection')); await wait(100); return 'goes on'; });
add('error: a thrown text', async () => { setTimeout(() => { throw 'expected: js text'; }, 0); await wait(100); return 'goes on'; });
add('error: in a command', async () => {
    RegisterCommand('parity_js_fails', () => { throw new Error('expected: js command'); }, false);
    ExecuteCommand('parity_js_fails');
    await wait(100);
    return 'goes on';
});
add('command: arguments', async () => {
    let got;
    RegisterCommand('parity_js', (...a) => { got = a; }, false);
    ExecuteCommand('parity_js one "two words"');
    await wait(100);
    return got;
});

setImmediate(async () => {
    const answers = {};
    for (const [name, fn] of cases) answers[name] = await attempt(fn);
    SaveResourceFile(me, 'answers.json', JSON.stringify(answers), -1);
});
