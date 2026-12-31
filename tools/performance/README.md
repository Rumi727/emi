# EMI 격리 성능 측정 도구 (`tools/performance`)

현재 체크아웃(`26.4` 브랜치)의 프로덕션 소스 파일을 **전혀 수정하지 않고**, 대상 git ref(`1.1.24+1.20.1`, `1.21.11`, `26.4`)를 일회용 `git archive` 디렉터리로 추출한 뒤 임시 Java 복사본에만 검증된 앵커(checked anchor)로 성능 계측을 주입해 빌드·수집·요약하는 Python 표준 라이브러리 전용 도구입니다.

## 구성 파일

- `profiles.py`: ref별 타깃 프로파일(`1.1.24+1.20.1` / JDK 17, `1.21.11` / JDK 21, `26.4` / JDK 25) 및 JDK 자동 탐색 로직
- `instrument.py`: 임시 복사본 전용 `EmiPerfProbe.java` 생성 및 앵커 일치 검증(`AnchorMismatchError`) 기반 코드 주입기
- `runner.py`: `list-profiles`, `prepare`, `compile`, `summarize`, `clean` CLI 러너 (해석된 commit SHA 기반 `git archive` 추출, 프로파일별 소유권 마커 `.emi-perf-workspace-owner.json` 검증 후에만 교체/삭제, 심볼릭 링크·저장소 루트/상위 경로·미소유 디렉터리 거부, `work-root` 재귀 삭제 금지)
- `summarize.py`: JSONL 원시 레코드 집계기(건수, median, p95, min/max/mean, 취소 건수 분리 집계)
- `test_performance_tooling.py`: stale worker 폐기, 앵커 실패, 첫 사이드바 recalculate 소비, CPU wall 프레임 간격 등 픽스처/단위 테스트

## 대상 프로파일 및 JDK

| 프로파일 / Git ref | 필요 JDK | 매핑 | Fabric 컴파일 태스크 |
| --- | --- | --- | --- |
| `1.1.24+1.20.1` | JDK 17 | Yarn | `:xplat:compileJava :fabric:compileJava` |
| `1.21.11` | JDK 21 | Yarn | `:xplat:compileJava :fabric:compileJava` |
| `26.4` | JDK 25 | Mojmap (`loom-no-remap`) | `:xplat:compileJava :fabric:compileJava` |

JDK 경로는 `~/.gradle/jdks`, `~/.jdks`, `/usr/lib/jvm`, `JAVA_HOME` 등에서 자동 탐색합니다. 직접 지정하려면 환경 변수(`EMI_PERF_JDK_17`, `EMI_PERF_JDK_21`, `EMI_PERF_JDK_25`) 또는 CLI 옵션(`--jdk-17`, `--jdk-21`, `--jdk-25`)을 사용하세요.

## 계측 항목 (`System.nanoTime` 기반 JSONL)

임시 워크스페이스에 주입되는 `dev.emi.emi.runtime.perf.EmiPerfProbe`는 아래 이벤트를 UTF-8 JSONL로 기록합니다.

1. **`search_apply`**: `EmiSearch.search` 호출 시점부터 `EmiSearch.apply`에서 `worker == currentWorker`가 일치해 적용된 시점까지의 시간.
2. **`search_cancelled`** (별도 집계):
   - `stale_worker_discarded`: 이전 워커가 `apply`에 도달했으나 `worker != currentWorker`여서 폐기된 경우
   - `superseded_in_loop`: 검색 루프 중 `this != currentWorker`로 조기 종료된 경우
   - `worker_exception`: 워커 실행 중 예외 발생
   - 취소/폐기된 워커는 `search_apply` 지연 통계에 절대 포함되지 않습니다.
3. **`search_sidebar_recalculate`** (별도 집계): 적용된 검색 결과(`EmiSearch.stacks`)를 소비하는 **최초의** `EmiScreenManager.recalculate()`에서 `apply -> recalculate 완료` 시간(`apply_to_recalculate_ns`)과 `repopulate` 자체 작업 시간(`recalculate_work_ns`)을 분리 기록합니다. 동일 결과에 대한 후속 `recalculate()` 호출은 중복 기록하지 않습니다.
4. **`search_bake`**: `EmiSearch.bake()` 소요 시간 및 베이크된 스택 수.
5. **`reload_complete`**: `EmiReloadManager.ReloadWorker` 리로드 시작부터 `status = 2` 완료까지의 시간.
6. **`inventory_frame_cpu_wall_interval`**: `HandledScreenMixin.renderForeground` 기준 인벤토리 화면 프레임 간 **CPU wall-clock 간격** (`timing_domain: "cpu_wall_interval_not_gpu"`).
   - 주의: 이는 GPU 프레임 타임이 아니라 렌더 스레드의 CPU wall-clock 프레임 간격입니다. 화면 인스턴스가 바뀌면 이전 타임스탬프를 초기화해 화면 전환 공백이 섞이지 않도록 합니다.

### 런타임 프로브 옵션 (추후 게임 실행 시)

일회용 워크스페이스에서 Fabric 클라이언트를 실행할 때 JVM 프로퍼티 또는 환경 변수로 출력 경로를 지정할 수 있습니다.

- `-Demi.perf.output=/path/to/records.jsonl` (또는 `EMI_PERF_OUTPUT`)
- `-Demi.perf.profile=26.4` (또는 `EMI_PERF_PROFILE`)
- `-Demi.perf.ref=26.4` (또는 `EMI_PERF_REF`)
- `-Demi.perf.enabled=true|false` (또는 `EMI_PERF_ENABLED`)

## 사용 예시

```bash
# 1) 프로파일 및 자동 감지된 JDK 확인
python3 tools/performance/runner.py list-profiles

# 2) 3개 ref의 일회용 git archive 준비 + checked-anchor 계측 주입
python3 tools/performance/runner.py prepare

# 3) 3개 ref 모두 준비 및 Fabric 컴파일 검증 (JDK 17 / 21 / 25)
python3 tools/performance/runner.py compile

# 특정 ref만 지정하는 경우
python3 tools/performance/runner.py compile --profiles 26.4

# 4) 수집된 JSONL 원시 레코드 요약 (건수 / median / p95)
python3 tools/performance/runner.py summarize /path/to/records.jsonl --json-out summary.json --md-out summary.md

# 5) 도구 소유 마커가 검증된 프로파일 워크스페이스만 안전 정리 (work-root 자체는 삭제하지 않음)
python3 tools/performance/runner.py clean

# 6) 픽스처 및 앵커 검증 테스트 실행
python3 -m unittest discover -s tools/performance -p 'test_*.py' -v
```
