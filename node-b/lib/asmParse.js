'use strict';

var path = require('path');
var XLSX = require('xlsx');
var files = require('./files');
var log = require('./log');

var ASM_LINE_SHEETS = {
  'KOREAHITEK-A_LINE': 'A',
  'KOREAHITEK-B_LINE': 'B',
};

function parseAsmDate(filename, m3Value) {
  var m = String(filename).match(/\((\d{1,2}[A-Za-z]{3}\d{4})\)/);
  if (m) {
    var d = files.parseAsmParenDate(m[1]);
    if (d) return d;
  }
  if (m3Value != null && String(m3Value).trim()) {
    var text = String(m3Value).trim();
    var formats = [
      function (t) {
        // July 25, 2026
        var mm = t.match(/^([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})$/);
        if (!mm) return null;
        var mon = monthName(mm[1]);
        if (mon == null) return null;
        return new Date(Date.UTC(+mm[3], mon, +mm[2]));
      },
      function (t) {
        // 25-Jul-2026
        var mm = t.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{4})$/);
        if (!mm) return null;
        var d2 = files.parseAsmParenDate(mm[1] + mm[2] + mm[3]);
        return d2;
      },
      function (t) {
        var mm = t.match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (!mm) return null;
        return new Date(Date.UTC(+mm[1], +mm[2] - 1, +mm[3]));
      },
      function (t) {
        var mm = t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
        if (!mm) return null;
        return new Date(Date.UTC(+mm[3], +mm[1] - 1, +mm[2]));
      },
    ];
    for (var i = 0; i < formats.length; i++) {
      var got = formats[i](text);
      if (got) return got;
    }
  }
  return new Date(Date.UTC(1970, 0, 1));
}

function monthName(name) {
  var map = {
    january: 0, february: 1, march: 2, april: 3, may: 4, june: 5,
    july: 6, august: 7, september: 8, october: 9, november: 10, december: 11,
  };
  return map[String(name).toLowerCase()];
}

function parseAsmLine(b3Value, defaultLine) {
  if (b3Value == null) return defaultLine;
  var text = String(b3Value).toUpperCase();
  var m = text.match(/([AB])_LINE/);
  if (m) return m[1];
  m = text.match(/\\([AB])(?:_|$|\))/);
  if (m) return m[1];
  return defaultLine;
}

function cellNum(row, idx) {
  var v = row[idx];
  if (v == null || v === '') return 0;
  var n = parseFloat(v);
  if (isNaN(n)) return 0;
  return Math.trunc(n);
}

function parseAsmExcelFile(filePath) {
  var filename = path.basename(filePath);
  var wb = XLSX.readFile(filePath, { cellDates: false, raw: true });
  var names = wb.SheetNames || [];
  var missing = Object.keys(ASM_LINE_SHEETS).filter(function (s) {
    return names.indexOf(s) < 0;
  });
  if (missing.length === Object.keys(ASM_LINE_SHEETS).length) {
    throw new Error('ASM line sheets not found in ' + filename + '. sheets=' + names.join(','));
  }

  var all = [];
  Object.keys(ASM_LINE_SHEETS).forEach(function (sheetName) {
    if (names.indexOf(sheetName) < 0) {
      log.warn('Sheet missing, skip: ' + sheetName);
      return;
    }
    var defaultLine = ASM_LINE_SHEETS[sheetName];
    var ws = wb.Sheets[sheetName];
    var b3 = ws.B3 ? ws.B3.v : null;
    var m3 = ws.M3 ? ws.M3.v : null;
    var dateParsed = parseAsmDate(filename, m3);
    var line = parseAsmLine(b3, defaultLine);

    // rows from Excel row 86 → sheet_to_json with header:1 gives 0-based array rows
    var matrix = XLSX.utils.sheet_to_json(ws, { header: 1, defval: null, raw: true });
    var sheetRows = [];
    for (var r = 85; r < matrix.length; r++) {
      var row = matrix[r] || [];
      var part = row[7];
      if (part == null || String(part).trim() === '') continue;
      var partS = String(part).trim();
      var up = partS.toUpperCase();
      if (up === 'COMPONENT' || up === 'PARTNUMBER' || up === 'PART NUMBER') continue;

      var usage = cellNum(row, 8);
      var wasted = cellNum(row, 9);
      var pickup = cellNum(row, 10);
      var recog = cellNum(row, 13);
      var splicing = cellNum(row, 18);
      var proerr = cellNum(row, 19);
      var placed = usage - wasted;
      var etc = wasted - pickup - recog - splicing - proerr;

      sheetRows.push({
        PartNumber: partS,
        CPN: partS,
        Usage: usage,
        Placed: placed,
        Wasted: wasted,
        PickupError: pickup,
        RecognitionError: recog,
        SplicingError: splicing,
        ProErr: proerr,
        Etc: etc,
        Date: files.formatDateYmd(dateParsed),
        Year: dateParsed.getUTCFullYear(),
        Month: dateParsed.getUTCMonth() + 1,
        Day: dateParsed.getUTCDate(),
        Line: line,
        WeekNum: files.isoWeek(dateParsed),
        _source_file: filePath,
      });
    }

    if (!sheetRows.length) return;

    // groupby sum
    var map = {};
    for (var i = 0; i < sheetRows.length; i++) {
      var row2 = sheetRows[i];
      var key = [
        row2.PartNumber, row2.CPN, row2.Date, row2.Year, row2.Month, row2.Day,
        row2.Line, row2.WeekNum, row2._source_file,
      ].join('\x1f');
      if (!map[key]) {
        map[key] = {
          PartNumber: row2.PartNumber,
          CPN: row2.CPN,
          Date: row2.Date,
          Year: row2.Year,
          Month: row2.Month,
          Day: row2.Day,
          Line: row2.Line,
          WeekNum: row2.WeekNum,
          _source_file: row2._source_file,
          Usage: 0,
          Placed: 0,
          Wasted: 0,
          PickupError: 0,
          RecognitionError: 0,
          SplicingError: 0,
          ProErr: 0,
          Etc: 0,
        };
      }
      var g = map[key];
      g.Usage += row2.Usage;
      g.Placed += row2.Placed;
      g.Wasted += row2.Wasted;
      g.PickupError += row2.PickupError;
      g.RecognitionError += row2.RecognitionError;
      g.SplicingError += row2.SplicingError;
      g.ProErr += row2.ProErr;
      g.Etc += row2.Etc;
    }
    Object.keys(map).forEach(function (k) {
      all.push(map[k]);
    });
  });

  return all;
}

function normalizeAsmRows(rows) {
  var FINAL = require('./config').FINAL_COLUMNS;
  var out = [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var usage = Number(r.Usage) || 0;
    var pickup = Number(r.PickupError) || 0;
    var recog = Number(r.RecognitionError) || 0;
    var errorRate = usage === 0 ? 0 : Math.round(((pickup + recog) / usage) * 1e6) / 1e6;
    var unit = Number(r._unitCost) || 0;
    var wasted = Number(r.Wasted) || 0;
    var obj = {
      Date: r.Date || '1970-01-01',
      Year: r.Year || 1970,
      Month: r.Month || 1,
      Day: r.Day || 1,
      Line: r.Line || '',
      PartNumber: r.PartNumber || '',
      Usage: usage,
      Placed: Number(r.Placed) || 0,
      Wasted: wasted,
      PickupError: pickup,
      RecognitionError: recog,
      SplicingError: Number(r.SplicingError) || 0,
      ProErr: Number(r.ProErr) || 0,
      Etc: Number(r.Etc) || 0,
      Package: r.Package == null || r.Package === 'nan' ? '' : String(r.Package),
      WeekNum: r.WeekNum || 1,
      Cost: Math.trunc(unit * wasted),
      ErrorRate: errorRate,
      Spec: r.Spec == null || r.Spec === 'nan' ? '' : String(r.Spec),
      cost2: null,
    };
    out.push(obj);
  }
  // ensure column order objects only have FINAL fields
  return out.map(function (o) {
    var n = {};
    for (var c = 0; c < FINAL.length; c++) n[FINAL[c]] = o[FINAL[c]];
    return n;
  });
}

module.exports = {
  parseAsmExcelFile: parseAsmExcelFile,
  normalizeAsmRows: normalizeAsmRows,
};
