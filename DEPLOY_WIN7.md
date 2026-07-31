# Windows 7 (ASM B PC) 배포 안내

## 권장: Node 12 exe (재부팅·KB/VC++/Python 불필요)

B PC에서 `outdoor-relay.exe`가 이미 동작한다면 **같은 방식**으로 배포합니다.

### 1) 개발 PC에서 빌드

```bat
cd node-b
npm install
npm run build
```

### 2) B PC에 복사

```
SMT_PnP_Collector_B.exe
sql-wasm.wasm
start-collector-b-hidden.vbs
config.json          ← B PC 경로로 수정
archive\partmaster.csv
```

`MERGE\SMTPnPLog.db` / `collector_state.db` 경로는 `config.json`의 `MERGE_DB` / `STATE_DB`와 맞출 것.

### 3) 실행

```bat
SMT_PnP_Collector_B.exe --once
```

상주: `start-collector-b-hidden.vbs` → 작업 스케줄러(로그온 시).

상세: `node-b\README.md`

### A PC

기존 Python exe **role a** (한화 → `A_OUTBOX` **CSV**).  
A용 exe를 CSV outbox 반영본으로 다시 빌드·배포하세요.

---

## (비권장) Python 3.8 소스 / Win7 exe

KB2999226 + VC++ + Python 3.8 설치 시 **재부팅**이 필요할 수 있어 라인 PC에는 비권장.

1. [KB2999226](https://www.microsoft.com/en-us/download/details.aspx?id=48234) → `Windows6.1-KB2999226-x64.msu`
2. [VC++ 2015-2022 x64](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)
3. [Python 3.8.10 64-bit](https://www.python.org/downloads/release/python-3810/)
4. `run_on_win7.bat` 또는 `build_exe_win7.bat`

**Python 3.13으로 만든 `SMT_PnP_Collector.exe`는 Win7에서 실행 불가**합니다.

---

## A vs B

| PC | 권장 |
|----|------|
| A (한화, Win10+) | `SMT_PnP_Collector.exe` role **a** |
| B (ASM, Win7) | `SMT_PnP_Collector_B.exe` (Node12) |
