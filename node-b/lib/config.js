'use strict';

var fs = require('fs');
var path = require('path');

var FINAL_COLUMNS = [
  'Date', 'Year', 'Month', 'Day', 'Line',
  'PartNumber', 'Usage', 'Placed', 'Wasted',
  'PickupError', 'RecognitionError', 'SplicingError', 'ProErr', 'Etc',
  'Package', 'WeekNum', 'Cost', 'ErrorRate', 'Spec', 'cost2',
];

function baseDir() {
  if (process.pkg) {
    return path.dirname(process.execPath);
  }
  return path.resolve(__dirname, '..', '..');
}

/** Notepad UTF-8 BOM / UTF-16 등 대응 */
function readTextFile(filePath) {
  var buf = fs.readFileSync(filePath);
  if (!buf.length) return '';

  // UTF-8 BOM EF BB BF
  if (buf.length >= 3 && buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf) {
    return buf.slice(3).toString('utf8');
  }
  // UTF-16 LE BOM FF FE
  if (buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe) {
    return buf.slice(2).toString('utf16le');
  }
  // UTF-16 BE BOM FE FF
  if (buf.length >= 2 && buf[0] === 0xfe && buf[1] === 0xff) {
    var swap = Buffer.alloc(buf.length - 2);
    for (var i = 2; i + 1 < buf.length; i += 2) {
      swap[i - 2] = buf[i + 1];
      swap[i - 1] = buf[i];
    }
    return swap.toString('utf16le');
  }

  var text = buf.toString('utf8');
  // 디코딩 후에도 BOM 문자가 남는 경우
  if (text.charCodeAt(0) === 0xfeff) {
    text = text.slice(1);
  }
  return text.replace(/^\uFEFF/, '');
}

function load() {
  var root = baseDir();
  var cfgPath = path.join(root, 'config.json');
  if (process.pkg) {
    var beside = path.join(path.dirname(process.execPath), 'config.json');
    if (fs.existsSync(beside)) cfgPath = beside;
  } else if (!fs.existsSync(cfgPath)) {
    var local = path.join(__dirname, '..', 'config.json');
    if (fs.existsSync(local)) cfgPath = local;
  }

  if (!fs.existsSync(cfgPath)) {
    throw new Error('config.json not found: ' + cfgPath);
  }

  var text = readTextFile(cfgPath);

  var raw;
  try {
    raw = JSON.parse(text);
  } catch (e) {
    throw new Error(
      'config.json JSON 문법 오류: ' +
        (e.message || e) +
        '\n파일: ' +
        cfgPath +
        '\n\n※ 메모장에서 "UTF-8(BOM)"으로 저장하면 실패할 수 있습니다.\n' +
        '  → UTF-8 (BOM 없음)으로 다시 저장하거나, 배포된 config.b-pc.example.json 을 쓰세요.\n' +
        '※ UNC 경로 예: "\\\\\\\\172.22.100.200\\\\EX Report"'
    );
  }

  var paths = {
    ASM_RAW: raw.ASM_RAW,
    A_OUTBOX: raw.A_OUTBOX,
    B_OUTBOX: raw.B_OUTBOX,
    PARTMASTER: raw.PARTMASTER,
    ARCHIVE_ASM: raw.ARCHIVE_ASM,
    ARCHIVE_OUTBOX: raw.ARCHIVE_OUTBOX,
    STATE_DB: raw.STATE_DB,
    MERGE_DB: raw.MERGE_DB,
  };

  var fromDate = null;
  if (raw.PROCESS_FROM_DATE && String(raw.PROCESS_FROM_DATE).trim()) {
    var s = String(raw.PROCESS_FROM_DATE).trim();
    var p = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (p) {
      fromDate = new Date(Date.UTC(+p[1], +p[2] - 1, +p[3]));
    }
  }

  return {
    root: root,
    configPath: cfgPath,
    paths: paths,
    moveRawToArchive: !!raw.MOVE_RAW_TO_ARCHIVE,
    processFromDate: fromDate,
    asmPollSec: Number(raw.ASM_POLL_SEC) || 10800,
    mergePollSec: Number(raw.MERGE_POLL_SEC) || 600,
    loopTickSec: Number(raw.LOOP_TICK_SEC) || 30,
    FINAL_COLUMNS: FINAL_COLUMNS,
  };
}

module.exports = {
  baseDir: baseDir,
  load: load,
  readTextFile: readTextFile,
  FINAL_COLUMNS: FINAL_COLUMNS,
};
