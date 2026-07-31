'use strict';

var fs = require('fs');
var path = require('path');
var initSqlJs = require('sql.js');
var log = require('./log');
var files = require('./files');
var config = require('./config');

var FINAL_COLUMNS = config.FINAL_COLUMNS;
var SQL = null;

function wasmPath() {
  if (process.pkg) {
    return path.join(path.dirname(process.execPath), 'sql-wasm.wasm');
  }
  return path.join(__dirname, '..', 'node_modules', 'sql.js', 'dist', 'sql-wasm.wasm');
}

function ensureSql() {
  if (SQL) return Promise.resolve(SQL);
  var wasm = wasmPath();
  return initSqlJs({
    locateFile: function () {
      return wasm;
    },
  }).then(function (sql) {
    SQL = sql;
    return SQL;
  });
}

function Store(dbPath) {
  this.dbPath = dbPath;
  this._db = null;
}

Store.prototype._open = function () {
  var self = this;
  return ensureSql().then(function () {
    files.ensureDir(path.dirname(self.dbPath));
    var wal = self.dbPath + '-wal';
    if (fs.existsSync(wal)) {
      log.warn('WAL file present: ' + wal + ' (sql.js reads main DB file; close other writers if data looks stale)');
    }
    if (fs.existsSync(self.dbPath)) {
      var buf = fs.readFileSync(self.dbPath);
      self._db = new SQL.Database(buf);
    } else {
      self._db = new SQL.Database();
    }
    self._initSchema();
    return self;
  });
};

Store.prototype._initSchema = function () {
  var cols = [];
  for (var i = 0; i < FINAL_COLUMNS.length; i++) {
    var col = FINAL_COLUMNS[i];
    if (['Date', 'Line', 'PartNumber', 'Package', 'Spec'].indexOf(col) >= 0) {
      cols.push('"' + col + '" TEXT');
    } else if (col === 'ErrorRate' || col === 'cost2') {
      cols.push('"' + col + '" REAL');
    } else {
      cols.push('"' + col + '" INTEGER');
    }
  }
  this._db.run(
    'CREATE TABLE IF NOT EXISTS pnp_log (' +
      'id INTEGER PRIMARY KEY AUTOINCREMENT, ' +
      cols.join(', ') +
      ', source_file TEXT, ingested_at TEXT)'
  );
  this._db.run(
    'CREATE TABLE IF NOT EXISTS processed_files (' +
      'file_key TEXT PRIMARY KEY, ' +
      'path TEXT NOT NULL, ' +
      'role TEXT, ' +
      'rows INTEGER DEFAULT 0, ' +
      'processed_at TEXT NOT NULL)'
  );
  this._db.run('CREATE INDEX IF NOT EXISTS idx_pnp_date ON pnp_log(Date)');
  this._db.run('CREATE INDEX IF NOT EXISTS idx_pnp_line ON pnp_log(Line)');
};

Store.prototype._persist = function () {
  var data = this._db.export();
  var tmp = this.dbPath + '.tmp';
  fs.writeFileSync(tmp, Buffer.from(data));
  if (fs.existsSync(this.dbPath)) {
    try {
      fs.unlinkSync(this.dbPath);
    } catch (e) {
      // Windows: replace via rename after unlink fail
    }
  }
  try {
    fs.renameSync(tmp, this.dbPath);
  } catch (e) {
    fs.writeFileSync(this.dbPath, Buffer.from(data));
    try { fs.unlinkSync(tmp); } catch (e2) { /* ignore */ }
  }
  // sql.js does not maintain WAL — remove stale sidecars if we own the write
  try {
    if (fs.existsSync(this.dbPath + '-wal')) fs.unlinkSync(this.dbPath + '-wal');
    if (fs.existsSync(this.dbPath + '-shm')) fs.unlinkSync(this.dbPath + '-shm');
  } catch (e) {
    /* ignore */
  }
};

Store.prototype.close = function () {
  if (this._db) {
    this._db.close();
    this._db = null;
  }
};

Store.prototype.isProcessed = function (filePath) {
  var key;
  try {
    key = files.fileFingerprint(filePath);
  } catch (e) {
    return false;
  }
  var stmt = this._db.prepare('SELECT 1 FROM processed_files WHERE file_key = ?');
  stmt.bind([key]);
  var found = stmt.step();
  stmt.free();
  return found;
};

Store.prototype.markProcessed = function (filePath, role, rows) {
  rows = rows || 0;
  var key;
  var pathStr;
  try {
    key = files.fileFingerprint(filePath);
    pathStr = path.resolve(filePath);
  } catch (e) {
    key = String(filePath).toLowerCase();
    pathStr = String(filePath);
  }
  var now = new Date().toISOString();
  this._db.run(
    'INSERT INTO processed_files(file_key, path, role, rows, processed_at) VALUES (?, ?, ?, ?, ?) ' +
      'ON CONFLICT(file_key) DO UPDATE SET rows=excluded.rows, processed_at=excluded.processed_at, role=excluded.role',
    [key, pathStr, role, rows, now]
  );
  this._persist();
};

Store.prototype.appendPnpLog = function (rows, sourceFile) {
  if (!rows || !rows.length) return this.countPnp();
  var now = new Date().toISOString();
  var placeholders = FINAL_COLUMNS.map(function () { return '?'; }).concat(['?', '?']).join(',');
  var sql =
    'INSERT INTO pnp_log (' +
    FINAL_COLUMNS.map(function (c) { return '"' + c + '"'; }).join(',') +
    ', source_file, ingested_at) VALUES (' + placeholders + ')';

  this._db.run('BEGIN');
  try {
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var vals = [];
      for (var c = 0; c < FINAL_COLUMNS.length; c++) {
        var col = FINAL_COLUMNS[c];
        var v = r[col];
        if (v === null || typeof v === 'undefined' || v === '') {
          if (['Package', 'Spec', 'Date', 'Line', 'PartNumber'].indexOf(col) >= 0) {
            vals.push('');
          } else if (col === 'ErrorRate' || col === 'cost2') {
            vals.push(null);
          } else {
            vals.push(0);
          }
        } else if (col === 'cost2' && (v === 'NA' || v === 'nan')) {
          vals.push(null);
        } else {
          vals.push(v);
        }
      }
      vals.push(sourceFile);
      vals.push(now);
      this._db.run(sql, vals);
    }
    this._db.run('COMMIT');
  } catch (e) {
    try { this._db.run('ROLLBACK'); } catch (e2) { /* ignore */ }
    throw e;
  }
  this._persist();
  return this.countPnp();
};

Store.prototype.countPnp = function () {
  var stmt = this._db.prepare('SELECT COUNT(*) AS c FROM pnp_log');
  stmt.step();
  var row = stmt.getAsObject();
  stmt.free();
  return row.c || 0;
};

function openStore(dbPath) {
  var s = new Store(dbPath);
  return s._open();
}

module.exports = {
  openStore: openStore,
  Store: Store,
};
