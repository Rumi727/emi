# Fabric 26.4 실제 JEMI 고스트 드래그 앤 드롭 통합 검증 도구 (`tools/jemi`)

이 디렉터리에는 Fabric 26.4 클라이언트에서 실제 **JEI**, **mezz_config**, **Just Enough Professions (JEP)** 모드와 테스트 전용 JEI 픽스처 플러그인(`JemiGhostDragFixturePlugin`)을 함께 로드하고, 헤드리스 `gamescope` 안에서 실제 X11/XTest 마우스·키보드 입력으로 EMI 사이드바 고스트 드래그 앤 드롭 및 화면 닫기 취소 동작을 검증하는 이식 가능한(portable) 통합 테스트 도구가 들어 있습니다.

> 저장소에는 어떠한 바이너리(`.jar`, 스크린샷 `.png` 등), 자격 증명, 서드파티 코드도 포함하지 않습니다. JEI / `mezz_config` / JEP JAR 파일은 실행 시 명시적 CLI 인자로 전달해야 합니다.

## 구성 파일

- `fixture/JemiGhostDragFixturePlugin.java`: `InventoryScreen`에 `handler-1`(`slot1`)과 `handler-2`(`slot2`) 두 개의 JEI `IGhostIngredientHandler`를 등록하고, 읽기 전용 텔레메트리(`[JEMI-DRAG-FIXTURE]`)를 기록하는 픽스처 플러그인 소스 (저장소 프로덕션 소스를 수정하지 않고 실행 시 임시 스냅샷에만 주입됨)
- `run_jemi_drag_test.py`: 격리된 임시 스냅샷 생성, 픽스처 주입, 명시적 JAR 배치, `:fabric:compileJava` 검증, 헤드리스 `gamescope` 실행, 컴포지터/드라이버 종료 코드 분리 집계 및 최종 판정(`summary.json`)을 수행하는 메인 러너
- `drive_jemi_drag_test.py`: `gamescope` 내부의 Xwayland `DISPLAY`에 연결해 `libX11`/`libXtst`(XTest)로 싱글플레이어 월드 생성 → 인벤토리 열기 → `slot2` 드래그 앤 드롭 → `Escape` 화면 닫기 취소 및 F2 스크린샷 캡처를 수행하는 드라이버
- `jemi_log_parser.py`: `[JEMI-DRAG-FIXTURE]` 이벤트 파싱, 불변 조건 검증, `gamescope` 컴포지터 종료 코드와 드라이버 종료 코드 분리 판정 모듈
- `test_jemi_log_parser.py`: 익명화된 실제 형식 이벤트 기반 정상 케이스, 모든 불변 조건에 대한 네거티브 컨트롤, 컴포지터/드라이버 종료 코드 분리 및 임시 스냅샷 주입 단위 테스트

## 검증 불변 조건
크래프팅 테스트는 실제 인벤토리 화면에서 JEI 컨텍스트 전용 핸들러를 호출한다. 미리보기와 실행이 순서대로 한 번씩 호출되고 최대 수량 요청과 3×3 중앙 슬롯이 전달되는지 검증한다. 성공 시 `[JEMI-TRANSFER] PASS`가 기록된다. 테스트 핸들러는 패킷을 보내거나 재료를 이동하지 않는다. MezzConfig 0.7.3은 26.4.1에서 로드되지 않으므로 아래 예시는 26.4를 지정한다.

1. **양수 JEP 인덱스 (`JEP_INDEX`)**:
   - `totalRecipes > 0`, `jepCategories > 0`, `jepRecipes > 0`
   - `categories=[...]`가 비어 있지 않고 `jepCategories` 개수와 일치하며 각 카테고리 레시피 수가 양수
2. **테스트 1 — `slot2`로 실제 마우스 드래그 앤 드롭 (`test1_drag_drop`)**:
   - `handler-1`(`slot1`)과 `handler-2`(`slot2`) 모두 `doStart=true`로 정확히 1회씩 `start`
   - **`accept`는 전체 통틀어 정확히 1회이며 반드시 `handler-2`/`slot2`에서만 발생** (`handler-1` 수락 금지, 중복 수락 금지)
   - `accept`는 모든 `start` 이후, 모든 `complete` 이전에 발생
   - `handler-1`(`slot1`)과 `handler-2`(`slot2`) 모두 정확히 1회씩 `complete`
3. **테스트 2 — 드래그 중 `Escape` 화면 닫기 취소 (`test2_drag_cancel`)**:
   - `handler-1`(`slot1`)과 `handler-2`(`slot2`) 모두 `doStart=true`로 정확히 1회씩 `start`
   - **`accept`는 0회**
   - `handler-1`(`slot1`)과 `handler-2`(`slot2`) 모두 정확히 1회씩 `complete`
4. **컴포지터 종료 코드와 드라이버 종료 코드 분리**:
   - `gamescope --backend headless`는 드라이버와 클라이언트가 정상 종료(`driver_exit_code == 0`)한 뒤에도 컴포지터 정리 단계에서 시그널 종료 코드(예: `-11`)를 반환할 수 있습니다.
   - 내부 세션이 종료 직전 `driver_status.json`에 `driver_exit_code`를 별도로 기록하며, 외부 러너는 `driver_exit_code == 0`과 `jemi_log_parser` 검증 통과 여부로 최종 `PASS`/`FAIL`을 판정하고 `compositor_exit_code` 및 `compositor_teardown_warning`을 `summary.json`에 분리 기록합니다.
   - 반대로 `driver_status.json`이 생성되지 않았거나 `driver_exit_code != 0`이면 컴포지터 종료 코드와 무관하게 `FAIL` 처리됩니다.

## 사전 요구사항

- **Python 3.10+** (표준 라이브러리 + Linux X11 런타임 라이브러리 `libX11.so.6`, `libXtst.so.6`)
- **Git** (현재 작업 트리의 tracked + untracked non-ignored 파일 스냅샷 생성)
- **JDK 25** (`--java-home`, `JAVA25_HOME`, 또는 `JAVA_HOME`)
- **gamescope** (`PATH`에서 실행 가능해야 하며 `--backend headless` 지원 필요)
- **외부 모드 JAR 3종 (직접 준비 후 CLI로 지정)**:
  - JEI Fabric 26.4 JAR (`--jei-jar`)
  - `mezz_config` Fabric 26.4 JAR (`--mezz-config-jar`)
  - Just Enough Professions Fabric 26.4 JAR (`--jep-jar`)

## 실행 방법

### 1) 파서·불변 조건·네거티브 컨트롤 단위 테스트 실행

Minecraft 클라이언트나 외부 JAR 없이 즉시 실행할 수 있습니다.

```bash
python3 -m unittest discover -s tools/jemi -p 'test_*.py' -v
```

### 2) 실제 JEMI 통합 테스트 실행 (Fabric 26.4 + headless gamescope)

```bash
JAVA25_HOME=/path/to/jdk-25 \
  python3 tools/jemi/run_jemi_drag_test.py \
    --mc-target 26.4 \
    --jei-jar /path/to/jei-26.4-fabric.jar \
    --mezz-config-jar /path/to/mezz_config-26.4-fabric.jar \
    --jep-jar /path/to/JustEnoughProfessions-fabric-26.4.jar
```

### 주요 옵션

| 옵션 | 설명 |
| --- | --- |
| `--jei-jar <path>` | **(필수)** JEI Fabric JAR 파일 경로 |
| `--mezz-config-jar <path>` | **(필수)** `mezz_config` Fabric JAR 파일 경로 |
| `--jep-jar <path>` | **(필수)** Just Enough Professions Fabric JAR 파일 경로 |
| `--mc-target <ver>` | `versions/<ver>.properties` 대상 버전 (생략 시 `gradle.properties`의 `default_mc_target`) |
| `--java-home <path>` | JDK 25 경로 직접 지정 (생략 시 `JAVA25_HOME` → `JAVA_HOME` 순으로 탐색) |
| `--work-dir <path>` | 고유 임시 실행 디렉터리를 생성할 상위 디렉터리 (생략 시 OS 기본 임시 디렉터리) |
| `--timeout-scale <float>` | 드라이버 단계별 타임아웃 배율 (기본값: `1.0`) |
| `--cleanup-repo` | 실행 종료 후 임시 `repo` 스냅샷만 삭제하고 로그·스크린샷·JSON 결과는 보존 |
| `--cleanup-all` | 테스트 통과 시 임시 실행 디렉터리 전체 삭제 |

## 격리 및 안전 보장

- 저장소 원본 파일은 읽기 전용으로만 참조하며 수정하지 않습니다.
- `git ls-files --cached --others --exclude-standard -z`로 현재 작업 트리의 최신 변경 사항을 매 실행마다 새 임시 디렉터리(`<run_dir>/repo`)로 복사합니다.
- 임시 `fabric/run/options.txt`(`guiScale:2`, `fullscreen:false`, `pauseOnLostFocus:false`, `tutorialStep:none`, `onboardAccessibility:false`)와 임시 `fabric/run/mods/`를 새로 생성하므로 사용자의 Minecraft 설정, 자격 증명, 월드를 건드리지 않습니다.
- `gamescope` 실행 시 `DISPLAY`와 `WAYLAND_DISPLAY`를 해제하고 독립 프로세스 그룹으로 실행해 종료·오류 시 잔류 프로세스를 정리합니다.

## 출력 파일

실행이 끝나면 콘솔에 출력되는 `<run_dir>` 아래에 다음 파일이 생성됩니다.

- `summary.json`: `outcome`(`status`, `driver_exit_code`, `compositor_exit_code`, `compositor_teardown_warning`, `failure_reasons`), 검증 상세, 사용된 JAR 메타데이터, 로그 경로
- `driver_status.json`: `gamescope` 내부에서 기록한 드라이버 종료 코드 및 클라이언트 종료 여부
- `driver_result.json`: 수집된 `JEP_INDEX`, 화면 레이아웃 좌표, `test1_callbacks`, `test2_callbacks`, 파서 검증 결과
- `logs/compile.log`: 임시 스냅샷 `:fabric:compileJava` 빌드 로그
- `logs/gamescope.log`: 헤드리스 `gamescope` 컴포지터 로그
- `logs/runner.log`: 내부 세션 및 XTest 드라이버 로그
- `logs/client.log`: Fabric Minecraft 클라이언트 로그
- `screenshots/01_title_screen.png` ~ `08_after_screen_close_cancel.png`: 단계별 F2 스크린샷
