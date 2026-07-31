'use strict';

var path = require('path');
var fs = require('fs');
var log = require('./log');
var files = require('./files');
var asmParse = require('./asmParse');
var partmaster = require('./partmaster');
var configMod = require('./config');

function safeArchive(src, archiveRoot, relativeTo) {
  try {
    files.moveToArchive(src, archiveRoot, relativeTo);
    return true;
  } catch (e) {
    log.warn('Archive failed: ' + src + ' — ' + e.message);
    // DB에는 이미 들어간 상태 → outbox에 남지 않게 삭제
    try {
      fs.unlinkSync(src);
      log.warn('Removed from outbox (already in DB): ' + path.basename(src));
      return true;
    } catch (e2) {
      log.warn('Outbox delete also failed: ' + e2.message);
      return false;
    }
  }
}

function cleanupMergedOutbox(filePath, cfg) {
  /** 이미 merge된 파일이 outbox에 남은 경우 archive/삭제 재시도 */
  try {
    if (!fs.existsSync(filePath)) return;
    files.moveToArchive(filePath, cfg.paths.ARCHIVE_OUTBOX, null);
  } catch (e) {
    try {
      fs.unlinkSync(filePath);
      log.info('Cleaned leftover outbox: ' + path.basename(filePath));
    } catch (e2) {
      /* ignore */
    }
  }
}

function isAsmDayFile(filePath) {
  var name = path.basename(filePath).toLowerCase();
  var ext = path.extname(name);
  return (ext === '.xlsx' || ext === '.xls') && name.indexOf('day') >= 0;
}

function processAsmFile(filePath, pmCache, state, cfg) {
  if (!files.isAfterOrOn(filePath, cfg.processFromDate)) return null;
  if (state.isProcessed(filePath)) return null;
  if (!files.waitUntilStable(filePath)) {
    log.warn('Unstable file skipped: ' + filePath);
    return null;
  }

  var rows = asmParse.parseAsmExcelFile(filePath);
  if (!rows.length) {
    log.warn('No ASM data: ' + path.basename(filePath));
    state.markProcessed(filePath, 'asm', 0);
    if (cfg.moveRawToArchive) {
      safeArchive(filePath, cfg.paths.ARCHIVE_ASM, cfg.paths.ASM_RAW);
    }
    return null;
  }

  partmaster.mergeByCpn(rows, pmCache.get());
  var normalized = asmParse.normalizeAsmRows(rows);

  var stamp = files.formatStamp(new Date());
  var outName = 'asm_' + files.safeStem(path.basename(filePath)) + '_' + stamp + '.csv';
  var outPath = path.join(cfg.paths.B_OUTBOX, outName);
  files.ensureDir(cfg.paths.B_OUTBOX);
  files.atomicWriteCsv(normalized, cfg.FINAL_COLUMNS, outPath);

  state.markProcessed(filePath, 'asm', normalized.length);
  if (cfg.moveRawToArchive) {
    safeArchive(filePath, cfg.paths.ARCHIVE_ASM, cfg.paths.ASM_RAW);
  }
  log.info('B outbox <- ' + outName + ' (' + normalized.length + ' rows)');
  return outPath;
}

function coerceOutboxRows(rawRows) {
  var FINAL = configMod.FINAL_COLUMNS;
  var out = [];
  for (var i = 0; i < rawRows.length; i++) {
    var r = rawRows[i];
    var obj = {};
    for (var c = 0; c < FINAL.length; c++) {
      var col = FINAL[c];
      var v = r[col];
      if (v == null || v === '') {
        if (['Package', 'Spec', 'Date', 'Line', 'PartNumber'].indexOf(col) >= 0) {
          obj[col] = '';
        } else if (col === 'cost2') {
          obj[col] = null;
        } else if (col === 'ErrorRate') {
          obj[col] = 0;
        } else {
          obj[col] = 0;
        }
      } else if (col === 'ErrorRate') {
        obj[col] = parseFloat(v) || 0;
      } else if (col === 'cost2') {
        if (v === 'NA' || v === 'nan' || v === '') obj[col] = null;
        else {
          var f = parseFloat(v);
          obj[col] = isNaN(f) ? null : f;
        }
      } else if (['Date', 'Line', 'PartNumber', 'Package', 'Spec'].indexOf(col) >= 0) {
        obj[col] = String(v);
      } else {
        var n = parseFloat(v);
        obj[col] = isNaN(n) ? 0 : Math.trunc(n);
      }
    }
    out.push(obj);
  }
  return out;
}

function mergeOutboxFile(filePath, state, mergeDb, cfg) {
  if (state.isProcessed(filePath)) return false;
  if (!files.waitUntilStable(filePath)) return false;
  var ext = path.extname(filePath).toLowerCase();
  if (ext === '.parquet') {
    log.warn(
      'Skip parquet (Node B reads CSV only). Redeploy A to write CSV, or convert: ' +
        path.basename(filePath)
    );
    return false;
  }
  if (ext !== '.csv') return false;

  var raw = files.readCsvFile(filePath);
  var rows = coerceOutboxRows(raw);
  var total = mergeDb.appendPnpLog(rows, path.basename(filePath));
  state.markProcessed(filePath, 'merge', rows.length);
  safeArchive(filePath, cfg.paths.ARCHIVE_OUTBOX, null);
  log.info(
    'MERGE_DB <- ' + path.basename(filePath) + ' (+' + rows.length + ' rows, total ' + total + ')'
  );
  return true;
}

function scanAsm(pmCache, state, cfg) {
  var stats = { found: 0, day: 0, processed: 0, skip_date: 0, skip_done: 0, skip_not_day: 0 };
  var list = files.listFiles(cfg.paths.ASM_RAW, ['.xlsx', '.xls']);
  for (var i = 0; i < list.length; i++) {
    var p = list[i];
    stats.found += 1;
    if (!isAsmDayFile(p)) {
      stats.skip_not_day += 1;
      continue;
    }
    stats.day += 1;
    try {
      if (!files.isAfterOrOn(p, cfg.processFromDate)) {
        stats.skip_date += 1;
        continue;
      }
      if (state.isProcessed(p)) {
        stats.skip_done += 1;
        continue;
      }
      if (processAsmFile(p, pmCache, state, cfg)) {
        stats.processed += 1;
      }
    } catch (e) {
      log.error('ASM failed: ' + p + ' — ' + (e.stack || e.message));
    }
  }
  return stats;
}

function scanMerge(state, mergeDb, cfg) {
  var count = 0;
  var cleaned = 0;
  var roots = [cfg.paths.A_OUTBOX, cfg.paths.B_OUTBOX];
  for (var r = 0; r < roots.length; r++) {
    var list = files.listFiles(roots[r], ['.csv', '.parquet']);
    for (var i = 0; i < list.length; i++) {
      try {
        if (state.isProcessed(list[i])) {
          cleanupMergedOutbox(list[i], cfg);
          cleaned += 1;
          continue;
        }
        if (mergeOutboxFile(list[i], state, mergeDb, cfg)) count += 1;
      } catch (e) {
        log.error('Merge failed: ' + list[i] + ' — ' + (e.stack || e.message));
      }
    }
  }
  if (cleaned) {
    log.info('Outbox cleanup (already merged): ' + cleaned);
  }
  return count;
}

module.exports = {
  processAsmFile: processAsmFile,
  mergeOutboxFile: mergeOutboxFile,
  scanAsm: scanAsm,
  scanMerge: scanMerge,
};
