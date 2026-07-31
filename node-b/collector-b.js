'use strict';

/**
 * SMT PnP Collector — Role B only (ASM + MERGE)
 * Target: Windows 7 via pkg node12-win-x64
 *
 * Usage:
 *   SMT_PnP_Collector_B.exe
 *   SMT_PnP_Collector_B.exe --once
 *   run-collector-b.bat
 */

var fs = require('fs');
var path = require('path');
var childProcess = require('child_process');
var configMod = require('./lib/config');
var log = require('./lib/log');
var storeMod = require('./lib/store');
var partmaster = require('./lib/partmaster');
var pipeline = require('./lib/pipeline');
var trayMod = require('./lib/tray');

require('./lib/files');
require('./lib/asmParse');

function exeDir() {
  if (process.pkg) {
    return path.dirname(process.execPath);
  }
  return path.resolve(__dirname);
}

function writeCrash(msg) {
  var base = exeDir();
  var text = '[' + new Date().toISOString() + ']\n' + msg + '\n';
  try {
    fs.appendFileSync(path.join(base, 'collector-b.log'), '[ERROR] ' + text, 'utf8');
  } catch (e) {
    /* ignore */
  }
  try {
    fs.writeFileSync(path.join(base, 'collector-b-crash.txt'), text, 'utf8');
  } catch (e) {
    /* ignore */
  }
}

function pauseConsole(msg) {
  try {
    console.error('\n========== ERROR ==========');
    console.error(msg);
    console.error('===========================');
    console.error('See collector-b-crash.txt / collector-b.log');
  } catch (e) {
    /* ignore */
  }
  try {
    childProcess.execSync('cmd /c echo. & pause', {
      stdio: 'inherit',
      windowsHide: false,
    });
  } catch (e) {
    /* ignore */
  }
}

function fatal(e) {
  var msg = String(e && e.stack ? e.stack : e);
  writeCrash(msg);
  try {
    log.error(msg);
  } catch (e2) {
    /* ignore */
  }
  pauseConsole(msg);
  process.exitCode = 1;
}

function sleepMs(ms) {
  var sec = Math.max(1, Math.ceil(ms / 1000));
  try {
    childProcess.execSync('ping -n ' + (sec + 1) + ' 127.0.0.1 >nul', {
      windowsHide: true,
      stdio: 'ignore',
    });
  } catch (e) {
    var end = Date.now() + ms;
    while (Date.now() < end) {
      /* fallback */
    }
  }
}

process.on('uncaughtException', function (e) {
  fatal(e);
});
process.on('unhandledRejection', function (e) {
  fatal(e);
});

function main() {
  return Promise.resolve().then(function () {
    var once = process.argv.indexOf('--once') >= 0;
    var base = exeDir();
    log.init(base);

    log.info('SMT PnP Collector B starting');
    log.info('exeDir: ' + base);
    log.info('loading config.json...');

    var cfg = configMod.load();

    log.info('config: ' + cfg.configPath);
    log.info('ASM_RAW: ' + cfg.paths.ASM_RAW);
    log.info('A_OUTBOX: ' + cfg.paths.A_OUTBOX);
    log.info('B_OUTBOX: ' + cfg.paths.B_OUTBOX);
    log.info('MERGE_DB: ' + cfg.paths.MERGE_DB);
    log.info('STATE_DB: ' + cfg.paths.STATE_DB);
    log.info('PARTMASTER: ' + cfg.paths.PARTMASTER);

    if (!cfg.paths.PARTMASTER) {
      throw new Error('PARTMASTER not set in config.json');
    }
    if (!fs.existsSync(cfg.paths.PARTMASTER)) {
      throw new Error('PartMaster 파일 없음: ' + cfg.paths.PARTMASTER);
    }
    if (!cfg.paths.MERGE_DB) {
      throw new Error('MERGE_DB not set in config.json');
    }
    if (!cfg.paths.STATE_DB) {
      throw new Error('STATE_DB not set in config.json');
    }
    if (!cfg.paths.A_OUTBOX) {
      throw new Error('A_OUTBOX not set in config.json');
    }
    if (!cfg.paths.B_OUTBOX) {
      throw new Error('B_OUTBOX not set in config.json');
    }

    var wasmBeside = path.join(base, 'sql-wasm.wasm');
    if (process.pkg && !fs.existsSync(wasmBeside)) {
      throw new Error('sql-wasm.wasm 이 exe 옆에 없습니다: ' + wasmBeside);
    }

    log.info('loading partmaster...');
    var pm = new partmaster.PartMasterCache(cfg.paths.PARTMASTER);
    pm.get();

    var lastAsm = 0;
    var lastMerge = 0;
    var state = null;
    var mergeDb = null;
    var tray = null;
    var stopping = false;

    function ensureStores() {
      var p = Promise.resolve();
      if (!state) {
        p = p.then(function () {
          log.info('Opening STATE_DB...');
          return storeMod.openStore(cfg.paths.STATE_DB).then(function (s) {
            state = s;
            log.info('STATE_DB ready');
          });
        });
      }
      if (!mergeDb) {
        p = p.then(function () {
          log.info('Loading MERGE_DB into memory (sql.js) — large DB may take time...');
          return storeMod.openStore(cfg.paths.MERGE_DB).then(function (s) {
            mergeDb = s;
            log.info('MERGE_DB ready, rows=' + mergeDb.countPnp());
          });
        });
      }
      return p;
    }

    function shutdown() {
      stopping = true;
      try {
        if (tray) tray.stop();
      } catch (e) {
        /* ignore */
      }
      try {
        if (state) state.close();
      } catch (e) {
        /* ignore */
      }
      try {
        if (mergeDb) mergeDb.close();
      } catch (e) {
        /* ignore */
      }
    }

    function tick(force) {
      if (stopping) return Promise.resolve();
      if (tray && tray.shouldQuit()) {
        log.info('Quit requested from tray');
        shutdown();
        return Promise.resolve();
      }

      var now = Date.now() / 1000;
      var doAsm = force || now - lastAsm >= cfg.asmPollSec;
      var doMerge = force || now - lastMerge >= cfg.mergePollSec;
      if (!doAsm && !doMerge) return Promise.resolve();

      return ensureStores().then(function () {
        if (stopping) return;
        if (doAsm) {
          if (tray) tray.setStatus('SMT B · ASM 스캔 중');
          var ast = pipeline.scanAsm(pm, state, cfg);
          log.info(
            'ASM scan: found=' +
              ast.found +
              ' day=' +
              ast.day +
              ' processed=' +
              ast.processed +
              ' skip_date=' +
              ast.skip_date +
              ' skip_done=' +
              ast.skip_done
          );
          lastAsm = Date.now() / 1000;
        }
        if (stopping) return;
        if (doMerge) {
          if (tray) tray.setStatus('SMT B · MERGE 중');
          var n = pipeline.scanMerge(state, mergeDb, cfg);
          log.info('MERGE scan: files=' + n + ' pnp_total=' + mergeDb.countPnp());
          lastMerge = Date.now() / 1000;
        }
        if (tray && !stopping) {
          tray.setStatus(
            'SMT B · OK  pnp=' + (mergeDb ? mergeDb.countPnp() : '?')
          );
        }
      });
    }

    if (!once) {
      tray = trayMod.startTray({
        baseDir: base,
        title: 'SMT PnP Collector B',
      });
      if (tray.ok) {
        log.info('Tray icon started (right-click: Open Log / Exit)');
        // 트레이 기동 실패 여부 稍后 확인
        setTimeout(function () {
          try {
            if (fs.existsSync(tray.errLog)) {
              log.warn(
                'Tray error file: ' +
                  tray.errLog +
                  ' — ' +
                  fs.readFileSync(tray.errLog, 'utf8').slice(0, 500)
              );
            }
          } catch (e) {
            /* ignore */
          }
        }, 3000);
      } else {
        log.warn(
          'Tray icon failed: ' +
            (tray.error && tray.error.message ? tray.error.message : tray.error)
        );
      }
    }

    log.info('first scan starting...');
    return tick(true).then(function () {
      if (once || stopping) {
        log.info(once ? 'Done (--once)' : 'Stopped');
        shutdown();
        return;
      }
      log.info(
        'Polling ASM every ' +
          cfg.asmPollSec +
          's, MERGE every ' +
          cfg.mergePollSec +
          's (tick ' +
          cfg.loopTickSec +
          's). Tray icon active.'
      );
      function loop() {
        if (stopping || (tray && tray.shouldQuit())) {
          log.info('Stopping...');
          shutdown();
          return Promise.resolve();
        }
        return tick(false)
          .then(function () {
            if (stopping) return;
            sleepMs(cfg.loopTickSec * 1000);
            return loop();
          })
          .catch(function (e) {
            log.error('Tick error: ' + (e.stack || e.message));
            sleepMs(cfg.loopTickSec * 1000);
            return loop();
          });
      }
      return loop();
    });
  });
}

main().catch(fatal);
