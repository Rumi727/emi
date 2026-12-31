# Fabric / NeoForge 26.4.x 멀티플레이어 EMI 레시피 동기화/리로드 회귀 검증 도구

이 디렉터리에는 Fabric 및 NeoForge 26.4.x 환경에서 실제 전용 서버와 실제 클라이언트를 연결해 EMI 레시피 인덱스 동기화, 서버 `/reload` 반영, 출력 인덱스(`getRecipesByOutput`), 재접속 동작을 자동으로 검증하는 이식 가능한(portable) 통합 테스트 러너가 들어 있습니다.

## 구성 파일

- `run_mp_test.py`: Fabric/NeoForge 공용 멀티플레이어 회귀 테스트 러너 (`--loader fabric|neoforge` 지원)
- `run_fabric_mp_test.py`: 기존 Fabric 호출 경로 호환용 엔트리포인트 (기본 `--loader fabric`, `--loader neoforge` 전달도 지원)
- `probe/EmiMpTestProbe.java`: Fabric/NeoForge 공용 테스트 전용 클라이언트 프로브 소스 (저장소 프로덕션 소스를 수정하지 않고, 실행 시 임시 `client-src` 복사본에만 주입됨)

## 검증 시나리오

실제 로컬 전용 서버(`127.0.0.1:<free-port>`)와 실제 클라이언트 간 멀티플레이어 세션에서 다음 5단계를 순서대로 검증합니다.

1. **초기 접속 (`1_initial_connect`)**: `emi_test:dirt_to_diamond` 레시피 부재, `onServer=true`, `usingFallback=false`, 다이아몬드/에메랄드 출력 인덱스 부재 확인 및 기준 레시피 수(`baseline`) 기록
2. **레시피 추가 + `/reload` (`2_add_diamond_reload`)**: 데이터팩에 `dirt -> diamond` 레시피 추가 후 서버 `/reload` → 클라이언트 EMI 인덱스에서 레시피 존재, `outputs=[minecraft:diamond*1]`, `inDiamondOutputs=true`, `inEmeraldOutputs=false`, `totalRecipes == baseline + 1` 검증
3. **레시피 변경 + `/reload` (`3_change_emerald_reload`)**: 결과를 `dirt -> emerald`로 변경 후 `/reload` → `outputs=[minecraft:emerald*1]`, `inDiamondOutputs=false`, `inEmeraldOutputs=true`, `totalRecipes == baseline + 1` 검증
4. **레시피 삭제 + `/reload` (`4_remove_reload`)**: 레시피 파일 삭제 후 `/reload` → 레시피 부재, 출력 인덱스 모두 `false`, `totalRecipes == baseline` 검증
5. **연결 해제 및 재접속 (`5_reconnect`)**: 1차 클라이언트 정상 종료 후 2차 클라이언트로 재접속 → `onServer=true`, `usingFallback=false`, 레시피 부재, 출력 인덱스 모두 `false`, `totalRecipes == baseline` 검증

고정된 버전별 레시피 개수에 의존하지 않고, 실행 시점의 기준 레시피 수 대비 상대적 변화(`+1`, `+1`, `0`, `0`)로 검증합니다.

### 선택적 빈 레시피 동기화 검증 (`--empty-sync`)

`--empty-sync` 옵션을 전달하면 Fabric과 NeoForge 모두에서 위 5단계를 그대로 수행한 뒤, 재접속한 동일 클라이언트 세션에서 아래 2단계를 추가로 검증합니다.

- 사전 기준 확인 (`5_reconnect`): 원본 수신 `RecipeMap`이 non-null(`rawRecipeMapNonNull=true`)이고 크기 `rawRecipeMapSize > 0`, 알려진 제작 레시피(`minecraft:crafting_table`)가 원본 맵과 구워진(baked) EMI 인덱스 모두에 존재함(`rawHasKnownRecipe=true`, `knownRecipePresent=true`)을 확인
6. **빈 레시피 필터 적용 + `/reload` (`6_empty_sync_filtered`)**: 데이터팩 `pack.mcmeta`에 하위 팩의 `recipe/.*`(및 `advancement/.*`) 리소스를 차단하는 `filter`를 적용하고 서버 `/reload` → 동일 클라이언트에서 `onServer=true`, `usingFallback=false`, `rawRecipeMapNonNull=true`, `rawRecipeMapSize == 0`, `rawHasKnownRecipe=false`, 구워진 EMI에서 `minecraft:crafting_table` 부재(`knownRecipePresent=false`) 검증 (양조/월드 상호작용 등 EMI 합성 카테고리에 의한 `totalRecipes >= 0` 허용)
7. **필터 제거 + `/reload` 복구 (`7_empty_sync_restored`)**: `pack.mcmeta`에서 `filter`를 제거하고 서버 `/reload` → 동일 클라이언트에서 `rawRecipeMapNonNull=true`, `rawRecipeMapSize == baseline_raw_recipe_map_size`(> 0), `rawHasKnownRecipe=true`, 구워진 EMI에서 `minecraft:crafting_table` 복구(`knownRecipePresent=true`), `totalRecipes == baseline` 검증

## 사전 요구사항

- **Python 3.10+** (표준 라이브러리만 사용)
- **Git** (현재 작업 트리의 tracked + untracked non-ignored 파일 스냅샷 생성에 사용)
- **JDK 25**: 환경 변수 `JAVA25_HOME` 또는 `JAVA_HOME` (또는 `--java-home` 인자)으로 지정
- **헤드리스 디스플레이 래퍼** (Linux 기준): `gamescope` 또는 `xvfb-run` (`--display-mode=auto`가 자동 탐색, 활성 디스플레이에서 직접 실행하려면 `--display-mode=direct`)
- **Minecraft EULA 동의**: 로컬 테스트 서버 실행을 위해 `--accept-eula` 플래그를 명시적으로 전달해야 합니다.

## 실행 방법

```bash
# 기존 Fabric 호출 방식 (기본 로더: fabric, 기본 타깃: gradle.properties의 default_mc_target)
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_fabric_mp_test.py --accept-eula

# 공용 러너로 NeoForge 26.4 실행
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_mp_test.py --accept-eula --loader neoforge --mc-target 26.4

# 기존 엔트리포인트에 --loader neoforge 지정 실행도 동일하게 지원
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_fabric_mp_test.py --accept-eula --loader neoforge --mc-target 26.4

# Fabric 26.4 지정 실행
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_mp_test.py --accept-eula --loader fabric --mc-target 26.4

# NeoForge 26.4.1 빈 레시피 동기화(--empty-sync) 포함 실행
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_mp_test.py --accept-eula --loader neoforge --mc-target 26.4.1 --empty-sync

# Fabric 26.4.1 빈 레시피 동기화(--empty-sync) 포함 실행
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/multiplayer/run_mp_test.py --accept-eula --loader fabric --mc-target 26.4.1 --empty-sync
```

### 주요 옵션

| 옵션 | 설명 |
| --- | --- |
| `--accept-eula` | **(필수)** 임시 로컬 Minecraft 서버의 EULA(`https://aka.ms/MinecraftEULA`)에 명시적으로 동의 |
| `--loader <loader>` | 테스트할 모드로더 (`fabric` 또는 `neoforge`, 기본값: `fabric`) |
| `--mc-target <ver>` | `versions/<ver>.properties`에 정의된 대상 버전 (생략 시 `gradle.properties`의 `default_mc_target`) |
| `--java-home <path>` | JDK 25 경로 직접 지정 (생략 시 `JAVA25_HOME` → `JAVA_HOME` 순으로 탐색) |
| `--work-dir <path>` | 실행별 고유 임시 디렉터리를 생성할 상위 디렉터리 (생략 시 OS 기본 임시 디렉터리) |
| `--display-mode <mode>` | `auto`(기본값), `gamescope`, `xvfb`, `direct` 중 선택 |
| `--player-name <name>` | 오프라인 모드 로컬 테스트 플레이어 이름 (기본값: `emitestplayer`) |
| `--timeout-scale <float>` | 단계별 타임아웃 배율 (기본값: `1.0`) |
| `--empty-sync` | 기존 5단계 이후 동일 클라이언트에서 `recipe/` 필터 차단 + `/reload` 빈 동기화 및 필터 제거 + `/reload` 복구 단계(6~7단계) 추가 검증 |
| `--cleanup-sources` | 종료 후 임시 `server-src`/`client-src`는 삭제하고 로그와 `summary.json`만 유지 |
| `--cleanup-all` | 테스트 성공 시 임시 실행 디렉터리 전체 삭제 |

## 로더별 참고 사항

- **공통 계측(xplat)**: 임시 `client-src` 복사본의 `EmiReloadManager`, `PingS2CPacket`, `MinecraftClientMixin`에만 `EmiMpTestProbe`를 주입하므로 Fabric과 NeoForge가 동일한 프로브와 종료/연결 해제 훅을 공유합니다.
- **NeoForge 전용 설정**:
  - 임시 클라이언트 실행 디렉터리에 `config/neoforge-client.toml`(`showLoadWarnings = false`)을 생성해 모드 로드 경고 화면이 `--quickPlayMultiplayer` 자동 접속을 막지 않도록 합니다.
  - 임시 서버 `neoforge/build.gradle`에 `--nogui`를 추가해 헤드리스 환경에서 서버 GUI 창이 뜨지 않도록 합니다.

## 격리 및 안전 보장

- 저장소 원본 파일과 기존 임시 픽스처는 읽기 전용으로만 다루며 수정하지 않습니다.
- `git ls-files --cached --others --exclude-standard`를 사용해 현재 수정 사항과 `xplat/src/fallbackTest/` 같은 추적되지 않은 non-ignored 파일까지 모두 임시 픽스처로 복사합니다.
- 매 실행마다 OS 임시 경로 아래에 고유한 일회용 디렉터리(`emi-<loader>-<mc_target>-mp-<random>`)를 생성합니다.
- 서버는 `127.0.0.1` 루프백과 동적 할당된 빈 포트에만 바인딩되며, 사용자의 Minecraft 설정/자격 증명/월드를 사용하지 않습니다.
- 모든 자식 프로세스는 독립 프로세스 그룹으로 실행되며, 정상 종료/오류/`SIGINT`/`SIGTERM` 시 반드시 정리됩니다.

## 출력 및 증거 파일

실행이 끝나면 콘솔에 출력되는 고유 실행 디렉터리(`<run_dir>`)에 다음 증거 파일이 저장됩니다.

- `summary.json`: 로더(`loader`), 타깃 버전(`mc_target`), 서버 주소, 단계별 프로브 결과, 상대 레시피 수 변화, 종료 코드, 최종 `PASS`/`FAIL` 상태
- `probe.log`: 클라이언트 프로브가 기록한 `[EMI-MP-PROBE]` 이벤트 로그
- `server-compile.log`, `client-compile.log`: 임시 서버/클라이언트 `:<loader>:compileJava` 빌드 로그
- `server.log`: 로컬 전용 서버 로그
- `client-session1.log`, `client-session2-reconnect.log`: 1차 접속 및 2차 재접속 클라이언트 로그

> 참고: `gamescope --backend headless` 환경에서는 Minecraft와 Gradle이 `BUILD SUCCESSFUL`로 정상 종료된 뒤 gamescope 종료 단계에서 시그널 종료 코드(예: `-11`)가 기록될 수 있습니다. 실제 클라이언트 종료 여부는 `probe.log`의 `event=stop_requested`/`event=disconnect` 및 `server.log`의 플레이어 퇴장 로그로 함께 검증됩니다.
