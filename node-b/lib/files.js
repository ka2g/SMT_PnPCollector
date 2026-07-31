'use strict';

var fs = require('fs');
var path = require('path');

function sleep(ms) {
  var sab = null;
  // busy wait via Atomics if available; else sync loop with Date
  var end = Date.now() + ms;
  while (Date.now() < end) {
    /* spin — Node12 collector tick is 30s; stable wait uses short sleeps */
  }
}

function sleepSync(ms) {
  try {
    // Node 12+: child_process.execSync sleep via powershell is heavy; use spin for short waits
    var end = Date.now() + ms;
    while (Date.now() < end) { /* noop */ }
  } catch (e) {
    /* ignore */
  }
}

function waitUntilStable(filePath, checks, intervalMs, timeoutMs) {
  checks = checks || 2;
  intervalMs = intervalMs || 500;
  timeoutMs = timeoutMs || 60000;
  var deadline = Date.now() + timeoutMs;
  var last = null;
  var stable = 0;
  while (Date.now() < deadline) {
    var st;
    try {
      st = fs.statSync(filePath);
    } catch (e) {
      return false;
    }
    var mtimeNs = mtimeNsOf(st);
    var sig = st.size + '|' + mtimeNs;
    if (sig === last && st.size > 0) {
      stable += 1;
      if (stable >= checks) return true;
    } else {
      stable = 0;
      last = sig;
    }
    sleepSync(intervalMs);
  }
  return false;
}

function mtimeNsOf(st) {
  if (typeof st.mtimeNs !== 'undefined' && st.mtimeNs !== null) {
    return String(st.mtimeNs);
  }
  return String(Math.round(Number(st.mtimeMs) * 1e6));
}

function fileFingerprint(filePath) {
  var st = fs.statSync(filePath);
  var resolved = path.resolve(filePath).toLowerCase();
  return resolved + '|' + st.size + '|' + mtimeNsOf(st);
}

function safeStem(name) {
  var stem = path.basename(name, path.extname(name));
  return stem.replace(/[^\w\-]+/g, '_').slice(0, 120);
}

function extractFileDate(filePath) {
  var name = path.basename(filePath);
  var m = name.match(/\((\d{1,2}[A-Za-z]{3}\d{4})\)/);
  if (m) {
    var d = parseAsmParenDate(m[1]);
    if (d) return d;
  }
  var stamps = name.match(/(^|[^\d])(\d{14})([^\d]|$)/);
  if (stamps) {
    var ymd = stamps[2].slice(0, 8);
    var d2 = parseYmd(ymd);
    if (d2) return d2;
  }
  var m8 = name.match(/(^|[^\d])(\d{8})([^\d]|$)/);
  if (m8) {
    var d3 = parseYmd(m8[2]);
    if (d3) return d3;
  }
  try {
    var st = fs.statSync(filePath);
    var dt = new Date(st.mtimeMs);
    return new Date(Date.UTC(dt.getFullYear(), dt.getMonth(), dt.getDate()));
  } catch (e) {
    return null;
  }
}

function parseYmd(ymd) {
  var y = +ymd.slice(0, 4);
  var mo = +ymd.slice(4, 6);
  var da = +ymd.slice(6, 8);
  if (!y || !mo || !da) return null;
  return new Date(Date.UTC(y, mo - 1, da));
}

var MONTHS = {
  jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5,
  jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11,
};

function parseAsmParenDate(token) {
  // 25Jul2026
  var m = String(token).match(/^(\d{1,2})([A-Za-z]{3})(\d{4})$/);
  if (!m) return null;
  var mon = MONTHS[m[2].toLowerCase()];
  if (mon == null) return null;
  return new Date(Date.UTC(+m[3], mon, +m[1]));
}

function isAfterOrOn(filePath, fromDate) {
  if (!fromDate) return true;
  var fd = extractFileDate(filePath);
  if (!fd) return false;
  return fd.getTime() >= fromDate.getTime();
}

function listFiles(root, suffixes) {
  if (!fs.existsSync(root)) return [];
  var out = [];
  walk(root, suffixes, out);
  out.sort();
  return out;
}

function walk(dir, suffixes, out) {
  var entries;
  try {
    entries = fs.readdirSync(dir);
  } catch (e) {
    return;
  }
  for (var i = 0; i < entries.length; i++) {
    var name = entries[i];
    var full = path.join(dir, name);
    var st;
    try {
      st = fs.statSync(full);
    } catch (e) {
      continue;
    }
    if (st.isDirectory()) {
      walk(full, suffixes, out);
      continue;
    }
    if (!st.isFile()) continue;
    if (name.indexOf('~$') === 0 || /\.tmp$/i.test(name)) continue;
    var ext = path.extname(name).toLowerCase();
    if (suffixes.indexOf(ext) >= 0) out.push(full);
  }
}

function moveToArchive(src, archiveRoot, relativeTo) {
  var rel;
  if (relativeTo) {
    var absSrc = path.resolve(src);
    var absRel = path.resolve(relativeTo);
    if (absSrc.toLowerCase().indexOf(absRel.toLowerCase()) === 0) {
      rel = absSrc.slice(absRel.length).replace(/^[/\\]/, '');
    } else {
      rel = path.basename(src);
    }
  } else {
    rel = path.basename(src);
  }
  var dest = path.join(archiveRoot, rel);
  ensureDir(path.dirname(dest));
  if (fs.existsSync(dest)) {
    var stamp = formatStamp(new Date());
    var ext = path.extname(dest);
    var stem = path.basename(dest, ext);
    dest = path.join(path.dirname(dest), stem + '_' + stamp + ext);
  }
  // UNC → 로컬 등 볼륨이 다르면 rename 실패 → copy 후 원본 삭제
  try {
    fs.renameSync(src, dest);
  } catch (e) {
    try {
      if (typeof fs.copyFileSync === 'function') {
        fs.copyFileSync(src, dest);
      } else {
        fs.writeFileSync(dest, fs.readFileSync(src));
      }
    } catch (e2) {
      fs.writeFileSync(dest, fs.readFileSync(src));
    }
    fs.unlinkSync(src);
  }
  return dest;
}

function ensureDir(dir) {
  if (fs.existsSync(dir)) return;
  ensureDir(path.dirname(dir));
  try {
    fs.mkdirSync(dir);
  } catch (e) {
    if (!fs.existsSync(dir)) throw e;
  }
}

function formatStamp(d) {
  function z(n) { return n < 10 ? '0' + n : String(n); }
  return (
    d.getFullYear() +
    z(d.getMonth() + 1) +
    z(d.getDate()) +
    z(d.getHours()) +
    z(d.getMinutes()) +
    z(d.getSeconds())
  );
}

function atomicWriteCsv(rows, columns, dest) {
  ensureDir(path.dirname(dest));
  var tmp = dest + '.tmp';
  var lines = [columns.join(',')];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var cells = [];
    for (var c = 0; c < columns.length; c++) {
      cells.push(csvEscape(r[columns[c]]));
    }
    lines.push(cells.join(','));
  }
  // utf-8-sig for Excel/Power BI friendliness
  var bom = '\ufeff';
  fs.writeFileSync(tmp, bom + lines.join('\n'), 'utf8');
  if (fs.existsSync(dest)) fs.unlinkSync(dest);
  fs.renameSync(tmp, dest);
  return dest;
}

function csvEscape(val) {
  if (val === null || typeof val === 'undefined') return '';
  var s = String(val);
  if (/[",\r\n]/.test(s)) {
    return '"' + s.replace(/"/g, '""') + '"';
  }
  return s;
}

function parseCsv(text) {
  var rows = [];
  var i = 0;
  var field = '';
  var row = [];
  var inQuotes = false;
  // strip BOM
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  while (i < text.length) {
    var ch = text.charAt(i);
    if (inQuotes) {
      if (ch === '"') {
        if (text.charAt(i + 1) === '"') {
          field += '"';
          i += 2;
          continue;
        }
        inQuotes = false;
        i += 1;
        continue;
      }
      field += ch;
      i += 1;
      continue;
    }
    if (ch === '"') {
      inQuotes = true;
      i += 1;
      continue;
    }
    if (ch === ',') {
      row.push(field);
      field = '';
      i += 1;
      continue;
    }
    if (ch === '\r') {
      i += 1;
      continue;
    }
    if (ch === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
      i += 1;
      continue;
    }
    field += ch;
    i += 1;
  }
  if (field.length || row.length) {
    row.push(field);
    rows.push(row);
  }
  if (!rows.length) return [];
  var header = rows[0];
  var out = [];
  for (var r = 1; r < rows.length; r++) {
    if (rows[r].length === 1 && rows[r][0] === '') continue;
    var obj = {};
    for (var h = 0; h < header.length; h++) {
      obj[header[h]] = rows[r][h] != null ? rows[r][h] : '';
    }
    out.push(obj);
  }
  return out;
}

function readCsvFile(filePath) {
  var text = fs.readFileSync(filePath, 'utf8');
  return parseCsv(text);
}

function isoWeek(dateObj) {
  // ISO week number (Mon-based), matches Python date.isocalendar().week
  var d = new Date(Date.UTC(dateObj.getUTCFullYear(), dateObj.getUTCMonth(), dateObj.getUTCDate()));
  var dayNum = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dayNum);
  var yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
}

function formatDateYmd(d) {
  function z(n) { return n < 10 ? '0' + n : String(n); }
  return d.getUTCFullYear() + '-' + z(d.getUTCMonth() + 1) + '-' + z(d.getUTCDate());
}

module.exports = {
  waitUntilStable: waitUntilStable,
  fileFingerprint: fileFingerprint,
  mtimeNsOf: mtimeNsOf,
  safeStem: safeStem,
  extractFileDate: extractFileDate,
  isAfterOrOn: isAfterOrOn,
  listFiles: listFiles,
  moveToArchive: moveToArchive,
  ensureDir: ensureDir,
  formatStamp: formatStamp,
  atomicWriteCsv: atomicWriteCsv,
  readCsvFile: readCsvFile,
  isoWeek: isoWeek,
  formatDateYmd: formatDateYmd,
  parseAsmParenDate: parseAsmParenDate,
};
