'use strict';

var fs = require('fs');
var path = require('path');

var logPath = null;

function init(baseDir) {
  logPath = path.join(baseDir, 'collector-b.log');
}

function line(level, msg) {
  var ts = new Date().toISOString();
  var text = '[' + ts + '] [' + level + '] ' + msg;
  try {
    console.log(text);
  } catch (e) {
    /* ignore */
  }
  if (logPath) {
    try {
      fs.appendFileSync(logPath, text + '\n', 'utf8');
    } catch (e) {
      /* ignore */
    }
  }
}

module.exports = {
  init: init,
  info: function (m) { line('INFO', m); },
  warn: function (m) { line('WARN', m); },
  error: function (m) { line('ERROR', m); },
};
