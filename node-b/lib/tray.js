'use strict';

/**
 * Win7 트레이: PowerShell 대신 collector-b-tray.exe (WinForms winexe).
 * Win7에서 콘솔 없는 PowerShell은 GetBufferInfo 로 크래시함.
 */
var fs = require('fs');
var path = require('path');
var childProcess = require('child_process');

function resolveTrayExe(baseDir) {
  var names = ['collector-tray.exe', 'collector-b-tray.exe'];
  var dirs = [baseDir];
  dirs.push(path.join(__dirname, '..', 'tray-helper'));
  dirs.push(path.join(__dirname, '..'));
  for (var d = 0; d < dirs.length; d++) {
    for (var n = 0; n < names.length; n++) {
      var p = path.join(dirs[d], names[n]);
      if (fs.existsSync(p)) return p;
    }
  }
  return path.join(baseDir, 'collector-tray.exe');
}

function startTray(options) {
  var baseDir = options.baseDir;
  var title = options.title || 'SMT PnP Collector B';
  var quitFlag = path.join(baseDir, '.collector-b-quit');
  var statusFile = path.join(baseDir, '.collector-b-tray-status.txt');
  var errLog = path.join(baseDir, 'collector-b-tray-error.txt');
  var trayExe = resolveTrayExe(baseDir);

  try {
    if (fs.existsSync(quitFlag)) fs.unlinkSync(quitFlag);
  } catch (e) {
    /* ignore */
  }
  try {
    if (fs.existsSync(errLog)) fs.unlinkSync(errLog);
  } catch (e) {
    /* ignore */
  }
  try {
    fs.writeFileSync(statusFile, title, 'ascii');
  } catch (e) {
    /* ignore */
  }

  if (!fs.existsSync(trayExe)) {
    var msg =
      'collector-tray.exe missing next to collector. Rebuild with build_collector_b.bat';
    try {
      fs.writeFileSync(errLog, msg, 'utf8');
    } catch (e) {
      /* ignore */
    }
    return {
      ok: false,
      error: new Error(msg),
      errLog: errLog,
      shouldQuit: function () {
        return false;
      },
      setStatus: function () {},
      stop: function () {},
    };
  }

  var child = null;
  try {
    child = childProcess.spawn(trayExe, [baseDir], {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
      cwd: baseDir,
    });
    child.on('error', function (err) {
      try {
        fs.writeFileSync(errLog, String(err && err.stack ? err.stack : err), 'utf8');
      } catch (e2) {
        /* ignore */
      }
    });
    child.unref();
  } catch (e) {
    try {
      fs.writeFileSync(errLog, String(e && e.stack ? e.stack : e), 'utf8');
    } catch (e2) {
      /* ignore */
    }
    return {
      ok: false,
      error: e,
      errLog: errLog,
      shouldQuit: function () {
        return false;
      },
      setStatus: function () {},
      stop: function () {},
    };
  }

  return {
    ok: true,
    child: child,
    quitFlag: quitFlag,
    errLog: errLog,
    shouldQuit: function () {
      try {
        return fs.existsSync(quitFlag);
      } catch (e) {
        return false;
      }
    },
    setStatus: function (text) {
      try {
        var t = String(text || title);
        if (t.length > 63) t = t.substring(0, 63);
        fs.writeFileSync(statusFile, t, 'ascii');
      } catch (e) {
        /* ignore */
      }
    },
    stop: function () {
      try {
        fs.writeFileSync(quitFlag, '1', 'ascii');
      } catch (e) {
        /* ignore */
      }
    },
  };
}

module.exports = {
  startTray: startTray,
  resolveTrayExe: resolveTrayExe,
};
