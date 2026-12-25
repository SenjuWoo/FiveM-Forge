const db = exports.oxmysql;
onNet('ember_looks:save', (id) => db.update(`UPDATE ember_looks_${GetConvar('season', 'one')} SET seen = 1 WHERE id = ?`, [id]));
on('ember:loaded', (source) => db.query("SELECT * FROM ember_faces WHERE id = ?", [source]));
