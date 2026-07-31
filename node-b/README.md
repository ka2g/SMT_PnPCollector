# SMT PnP Collector B (Node 12 / Win7)

Windows 7 B PC용 **ASM + MERGE** 전용 수집기입니다.  
`outdoor-relay`와 동일하게 **pkg `node12-win-x64`** 로 exe를 만듭니다.  
**KB2999226 / VC++ / Python 설치·재부팅 불필요** (이미 `outdoor-relay.exe`가 도는 PC 기준).

## 역할

| | A PC (Win10+) | B PC (Win7) |
|--|---------------|-------------|
| 앱 | Python `SMT_PnP_Collector.exe` **role a** | **`SMT_PnP_Collector_B.exe`** |
| 작업 | 한화 → `A_OUTBOX` CSV | ASM day.xlsx → `B_OUTBOX` CSV + A/B outbox → `MERGE_DB` |

## 빌드 (개발 PC)

```bat
cd node-b
npm install
npm run build
```

결과 (`dist\`):

- `SMT_PnP_Collector_B.exe`
- `sql-wasm.wasm`  ← exe와 **반드시 같은 폴더**
- `start-collector-b-hidden.vbs`
- `COLLECTOR_B_README.md`

## B PC 배포

1. 폴더 예: `C:\SMT_PnP_B\`
2. 넣을 파일:
   - `SMT_PnP_Collector_B.exe`
   - `sql-wasm.wasm`
   - `start-collector-b-hidden.vbs`
   - `config.json` (경로를 B PC 기준으로 수정)
   - `archive\partmaster.csv` (config의 PARTMASTER 경로와 일치)
3. `MERGE\SMTPnPLog.db`, `MERGE\collector_state.db` 는 기존 공유/로컬 경로 유지
4. 테스트: 콘솔에서

```bat
SMT_PnP_Collector_B.exe --once
```

5. 상주: `start-collector-b-hidden.vbs` 를 작업 스케줄러 **로그온 시** 등록

## config.json (B에서 쓰는 키)

- `ASM_RAW`, `A_OUTBOX`, `B_OUTBOX`
- `PARTMASTER`, `ARCHIVE_ASM`, `ARCHIVE_OUTBOX`
- `STATE_DB`, `MERGE_DB`
- `PROCESS_FROM_DATE`, `ASM_POLL_SEC`, `MERGE_POLL_SEC`, `LOOP_TICK_SEC`
- `MOVE_RAW_TO_ARCHIVE`

한화 폴더 키는 B에서 무시됩니다.

## 주의

- Outbox는 **CSV** 입니다. A PC도 CSV를 쓰도록 Python 쪽을 맞춰 두었습니다.  
  예전에 남은 **`.parquet` outbox** 는 Node B가 건너뜁니다 → A를 새 exe로 재배포하거나, parquet는 Python merge로 한 번 비우세요.
- SQLite는 **sql.js**(순수 JS). MERGE_DB를 메모리에 올립니다. Power BI가 DB를 잠그면 저장이 실패할 수 있으니, 가능하면 새로고침 주기와 겹치지 않게 하세요.
- 로그: exe 옆 `collector-b.log`
