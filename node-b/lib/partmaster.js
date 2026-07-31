'use strict';

var fs = require('fs');
var iconv = require('iconv-lite');
var log = require('./log');

function PartMasterCache(filePath) {
  this.path = filePath;
  this._map = null;
  this._mtime = null;
}

PartMasterCache.prototype.get = function () {
  var st = fs.statSync(this.path);
  if (this._map && this._mtime === st.mtimeMs) return this._map;
  this._map = loadPartmaster(this.path);
  this._mtime = st.mtimeMs;
  log.info('PartMaster loaded: ' + Object.keys(this._map).length + ' CPNs');
  return this._map;
};

function loadPartmaster(filePath) {
  var buf = fs.readFileSync(filePath);
  var text = iconv.decode(buf, 'euc-kr');
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  var lines = text.split(/\r?\n/);
  if (!lines.length) return {};

  var header = parseLine(lines[0]);
  var cols = {};
  for (var i = 0; i < header.length; i++) {
    cols[String(header[i]).trim()] = i;
  }

  var cpnIdx = cols['CPN'] != null ? cols['CPN'] : cols['Part No.'];
  var pkgIdx = cols['Package2'] != null ? cols['Package2'] : cols['Package'];
  var specIdx = cols['Spec'];
  var costIdx = cols['Cost'];

  var map = {};
  if (cpnIdx == null) {
    // headerless fallback: 0,2,3,4
    for (var r = 0; r < lines.length; r++) {
      if (!lines[r]) continue;
      var cells = parseLine(lines[r]);
      if (cells.length < 5) continue;
      var cpn = String(cells[0]).trim();
      if (!cpn || cpn === 'Part No.' || cpn === 'CPN') continue;
      if (map[cpn]) continue;
      map[cpn] = {
        Package: cells[2] != null ? String(cells[2]) : '',
        Spec: String(cells[3] || '').replace(/,/g, ' '),
        Cost: toNum(cells[4]),
      };
    }
    return map;
  }

  for (var r2 = 1; r2 < lines.length; r2++) {
    if (!lines[r2]) continue;
    var cells2 = parseLine(lines[r2]);
    var cpn2 = String(cells2[cpnIdx] || '').trim();
    if (!cpn2) continue;
    if (map[cpn2]) continue;
    map[cpn2] = {
      Package: pkgIdx != null && cells2[pkgIdx] != null ? String(cells2[pkgIdx]) : '',
      Spec: specIdx != null ? String(cells2[specIdx] || '').replace(/,/g, ' ') : '',
      Cost: costIdx != null ? toNum(cells2[costIdx]) : 0,
    };
  }
  return map;
}

function parseLine(line) {
  var out = [];
  var field = '';
  var inQuotes = false;
  for (var i = 0; i < line.length; i++) {
    var ch = line.charAt(i);
    if (inQuotes) {
      if (ch === '"') {
        if (line.charAt(i + 1) === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      out.push(field);
      field = '';
    } else {
      field += ch;
    }
  }
  out.push(field);
  return out;
}

function toNum(v) {
  var n = parseFloat(String(v).replace(/,/g, ''));
  return isNaN(n) ? 0 : n;
}

function mergeByCpn(rows, partMap) {
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var cpn = String(r.CPN || '').trim();
    r.CPN = cpn;
    var pm = partMap[cpn];
    if (pm) {
      r.Package = pm.Package;
      r.Spec = pm.Spec;
      r._unitCost = pm.Cost;
    } else {
      if (r.Package == null) r.Package = '';
      if (r.Spec == null) r.Spec = '';
      r._unitCost = 0;
    }
  }
  return rows;
}

module.exports = {
  PartMasterCache: PartMasterCache,
  mergeByCpn: mergeByCpn,
};
