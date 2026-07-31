'use strict';

var fs = require('fs');
var path = require('path');

var root = path.resolve(__dirname, '..');
var dist = path.resolve(root, '..', 'dist');
if (!fs.existsSync(dist)) fs.mkdirSync(dist);

function copy(src, destName) {
  var dest = path.join(dist, destName || path.basename(src));
  fs.copyFileSync(src, dest);
  console.log('staged', dest);
}

copy(path.join(root, 'start-collector-b-hidden.vbs'));
copy(path.join(root, 'run-collector-b.bat'));
copy(path.join(root, 'check-config.bat'));
copy(path.join(root, 'fix-config-bom.bat'));
copy(path.join(root, 'strip-config-bom.vbs'));
copy(path.join(root, 'config.b-pc.example.json'));
copy(path.join(root, 'README.md'), 'COLLECTOR_B_README.md');

var trayExe = path.join(root, 'tray-helper', 'collector-tray.exe');
var trayExeB = path.join(root, 'tray-helper', 'collector-b-tray.exe');
if (fs.existsSync(trayExe)) {
  copy(trayExe, 'collector-tray.exe');
  copy(trayExe, 'collector-b-tray.exe');
} else if (fs.existsSync(trayExeB)) {
  copy(trayExeB, 'collector-b-tray.exe');
  copy(trayExeB, 'collector-tray.exe');
} else {
  console.warn('collector-tray.exe missing — run tray-helper\\build-tray.bat');
}

var wasmSrc = path.join(root, 'node_modules', 'sql.js', 'dist', 'sql-wasm.wasm');
if (fs.existsSync(wasmSrc)) {
  copy(wasmSrc, 'sql-wasm.wasm');
} else {
  console.warn('sql-wasm.wasm not found — run npm install in node-b first');
}

console.log('Done. Deploy folder: dist\\');
console.log('  SMT_PnP_Collector_B.exe');
console.log('  collector-tray.exe / collector-b-tray.exe  ← tray');
console.log('  sql-wasm.wasm');
console.log('  start-collector-b-hidden.vbs');
console.log('  config.json  (copy from project, edit B PC paths)');
console.log('  archive\\partmaster.csv');
