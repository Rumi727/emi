# EMI 포팅 가이드

이 문서는 이 저장소의 브랜치 기반 멀티버전 구조, 브랜치 로컬 빌드 디스패처 사용법, 신규 Minecraft 타깃 추가 및 검증 절차를 정리합니다.

## 1. 업스트림 배경 (메인테이너 발언과 커뮤니티 보고 구분)

외부 참고 링크는 **메인테이너 직접 발언**과 **커뮤니티 보고**를 구분하여 기록합니다.

- **메인테이너 직접 발언**
  - [PR #1274 코멘트](https://github.com/emilyploszaj/emi/pull/1274#issuecomment-6434148722): Yarn 매핑 기반 유지 방향과 Minecraft `1.21.11` 우선 대응 맥락을 언급함.
  - [Issue #785 코멘트](https://github.com/emilyploszaj/emi/issues/785#issuecomment-2480843191): 개발 시간 및 우선순위 제약을 설명함.
- **커뮤니티 보고 (참고용, 메인테이너 공식 발표 아님)**
  - [PR #1169 코멘트](https://github.com/emilyploszaj/emi/pull/1169#issuecomment-4826652936): 커뮤니티 기여 PR에서 보고된 BoM(Bill of Materials) 하이라이팅, 드래그 렌더링, JEMI 연동 관련 회귀(regression) 이슈.
  - [Issue #1069 코멘트](https://github.com/emilyploszaj/emi/issues/1069#issuecomment-3566884906): `1.21.1` 이후 클라이언트/서버 레시피 동기화 방식 변경과 이에 따른 로더별 API 대응 필요성에 대한 커뮤니티 보고.

## 2. 브랜치 모델 및 출처

각 Minecraft 메이저/매핑 라인은 저장소 루트에서 바로 빌드되는 독립 Git 브랜치로 관리합니다.

| 브랜치 | 대상 버전 | 매핑 / 형태 | 요구 JDK | 비고 및 출처 |
| --- | --- | --- | --- | --- |
| `1.21` | `1.21.1` | Yarn (업스트림 원형) | JDK 21 | 업스트림 `emilyploszaj/emi` `1.21` (`bb8caa4c`) 원형 유지 |
| `1.21.11` | `1.21.11` | Yarn 독립 브랜치 | JDK 21 | Fabric/NeoForge(및 `xplat`, `xplat:mojmap`) 빌드 대상. 업스트림 PR #1169(`66f0c0be`), `PF-EMI` `1.21.11`(`66a83331`), 업스트림 `1.21`(`bb8caa4c`) 반영 |
| `26.4` | `26.4`, `26.4.1` | 난독화 해제(unobfuscated) 독립 브랜치 | JDK 25 | Fabric/NeoForge 빌드 대상. `PF-EMI` `26.4.1`(`4b4a6405`) 및 `26.4`(`588562b2`) 기반, 불필요한 PF 전용 확장·서드파티 연동 제거 |

> 위 표의 각 타깃은 **빌드 대상**을 의미하며, 신규 타깃은 빌드 통과만으로 공식 지원으로 간주하지 않습니다. 신규 타깃을 지원 대상으로 확정하기 전에는 반드시 아래 아카이브 메타데이터 점검과 런타임 검증(테스트)을 거쳐야 합니다.

### 독립 루트 구조 (현재 브랜치: `26.4`)

- 모든 공유 Java 소스 및 리소스(업스트림 `1.21`에서 계승한 공용 소스 및 번역 파일 11개 포함)가 저장소 루트의 `xplat/`, `fabric/`, `neoforge/` 경로에 직접 포함됩니다.
- 타깃 프로파일은 루트 `versions/<target>.properties`에 위치하며, 루트 [target.gradle](./target.gradle)이 이를 탐색·검증합니다.
- 빌드 산출물은 타깃별로 `<module>/build/<mcTarget>/`에 격리되므로 `26.4`와 `26.4.1`을 연속 빌드해도 산출물이 덮어쓰이지 않습니다.
- Forge, 업스트림 배포 플러그인·자격 증명, 호환되지 않는 레거시 워크플로(`build.yml`, `release.yml`)는 포트 브랜치에서 제외됩니다.

## 3. 빌드 디스패처 (`tools/port.py`)

[tools/port.py](./tools/port.py)는 **Python 3.11+** 표준 라이브러리만 사용하는 크로스플랫폼 CLI로, 현재 브랜치 루트의 `versions/*.properties`만 탐색해 루트 Gradle 래퍼(`gradlew` / `gradlew.bat`)를 호출합니다.

### JDK 환경 변수

현재 브랜치의 요구 메이저 버전(`1.21.11` 브랜치는 JDK 21, `26.4` 브랜치는 JDK 25)에 따라 아래 순서로 JDK를 탐색하고 `javac -version`으로 메이저 버전 일치를 검증합니다.

1. `JAVA25_HOME` (`26.4` 브랜치) / `JAVA21_HOME` (`1.21.11` 브랜치)
2. `JAVA_HOME`
3. `PATH` 상의 `javac`

> `JAVA25_HOME`, `JAVA21_HOME`, `JAVA_HOME`은 **절대 경로**로 설정하는 것을 권장합니다(예: `JAVA25_HOME=/abs/path/to/jdk-25`).

### 주요 명령 (`26.4` 브랜치 기준)

```bash
# 현재 브랜치에서 탐색된 타깃, 요구 Java 버전, 루트 경로 확인
python3 tools/port.py list
python3 tools/port.py list --json

# 특정 타깃 빌드 (기본 --loader both: Fabric + NeoForge)
python3 tools/port.py build 26.4.1
python3 tools/port.py build 26.4.1 --loader fabric
python3 tools/port.py build 26.4 --loader neoforge

# 릴리스 버전 명명으로 26.4.1 빌드 (Git 커밋 해시 접미사 제외)
RELEASE=1 python3 tools/port.py build 26.4.1

# 실제 Gradle을 실행하지 않고 target, cwd, JAVA_HOME, 실행 명령만 확인
python3 tools/port.py build 26.4.1 --loader both --dry-run

# 루트 Gradle 래퍼 직접 실행
./gradlew printPortTarget
./gradlew -PmcTarget=26.4 build
./gradlew -PmcTarget=26.4.1 build
```

`RELEASE=1 python3 tools/port.py build 26.4.1` 실행 시 `build.gradle`의 버전 규칙에 따라 일반 빌드의 `-<git_short_hash>` 접미사가 생략되고 아래 경로에 산출물이 생성됩니다.

- Fabric: `fabric/build/26.4.1/libs/emi-1.1.24-rumi.1+26.4.1-fabric.jar` (함께 생성: `-api.jar`, `-dev.jar`, `-sources.jar`, `-filtered-sources.jar`)
- NeoForge: `neoforge/build/26.4.1/libs/emi-1.1.24-rumi.1+26.4.1-neoforge.jar` (함께 생성: `-api.jar`, `-dev.jar`, `-sources.jar`, `-filtered-sources.jar`)
- 참고: `RELEASE`를 설정하지 않은 일반 빌드는 `emi-1.1.24-rumi.1-<git_short_hash>+26.4.1-<loader>.jar` 형식으로 생성됩니다.

CLI 단위 테스트 및 CI([.github/workflows/port-build.yml](./.github/workflows/port-build.yml)):

```bash
python3 -m unittest discover -s tools -p 'test_*.py' -v
```

## 4. 신규 타깃 추가 및 포팅 절차

1. **호환 프로파일 복사**
   - 소스 호환이 가능한 브랜치의 `versions/`에서 가장 가까운 `<version>.properties`를 새 `<target>.properties`로 복사합니다.
   - [target.gradle](./target.gradle) 규칙상 `versions/` 아래의 ASCII 숫자 점 표기 정규 파일(`<version>.properties`)만 인식되며, 파일 내 `minecraft_version`은 파일명과 정확히 일치해야 합니다.
2. **모든 의존성 및 팩/메타데이터 필드 갱신**
   - `26.4` 브랜치(`versions/<target>.properties`): `minecraft_version`, `fabric_loader_version`, `fabric_api_version`, `fabric_api_min_version`, `neoforge_version`, `neoforge_version_range`, `neoforge_minecraft_range`, `jei_version`, `modmenu_version`, `pack_format`을 모두 갱신합니다.
   - 필요 시 루트 `gradle.properties`의 기본 타깃(`default_mc_target`) 갱신 여부를 검토합니다.
3. **API 변경(drift) 점검**
   - Minecraft/로더 API 변경은 우선 버전·로더 추상화 계층에서 흡수할 수 있는지 확인합니다.
     - `EmiPort`: [xplat/src/main/java/dev/emi/emi/EmiPort.java](./xplat/src/main/java/dev/emi/emi/EmiPort.java)
     - `EmiAgnos`: [xplat/src/main/java/dev/emi/emi/platform/EmiAgnos.java](./xplat/src/main/java/dev/emi/emi/platform/EmiAgnos.java)
     - `EmiDrawContext`: [xplat/src/main/java/dev/emi/emi/runtime/EmiDrawContext.java](./xplat/src/main/java/dev/emi/emi/runtime/EmiDrawContext.java)
   - 기존 브랜치 소스와 호환을 유지하기 어려운 대규모 API 변경이 있다면 동일 브랜치에 혼합하지 말고 별도 독립 브랜치 분리를 검토합니다.
4. **타깃별 분리된 출력 경로 확인**
   - 각 모듈의 빌드 산출물은 `<module>/build/<mcTarget>/`(예: `fabric/build/<mcTarget>/libs/`, `neoforge/build/<mcTarget>/libs/`)로 분리됩니다.
5. **기존 타깃과 신규 타깃 양쪽 로더 빌드 및 검증**
   - 신규 타깃뿐 아니라 같은 브랜치의 기존 타깃도 Fabric과 NeoForge 양쪽(`--loader both`)으로 모두 빌드해 회귀가 없는지 확인합니다.
   - 신규 타깃은 빌드 성공만으로 지원이 보장되지 않으므로, 지원 선언 전에 반드시 5절의 메타데이터 점검과 런타임 테스트를 완료해야 합니다.

## 5. 아카이브 메타데이터 및 런타임 체크리스트

### 아카이브 메타데이터 점검

빌드된 Fabric/NeoForge JAR 내부에서 아래 메타데이터 파일의 치환 값과 버전 제약이 타깃 프로파일과 일치하는지 확인합니다.

- Fabric: `fabric.mod.json` (`minecraft`, `fabricloader`, `fabric-api` 의존성, `id=emi`, 모드 버전)
- NeoForge: `META-INF/neoforge.mods.toml` (`neoforge` 버전 범위, `minecraft` 버전 범위, `modId=emi`, 모드 버전)
- 리소스/데이터 팩: `pack.mcmeta` (`pack_format` 등 팩 메타데이터)

### 런타임 검증 체크리스트

Fabric과 NeoForge 각각에서 아래 항목을 점검합니다.

- [ ] **Mixin**: 기동 및 화면 진입 시 Mixin 적용 실패·경고·크래시 없음
- [ ] **월드 / 리로드 / 연결 해제**: 싱글·멀티 월드 진입, `/reload` 리로드, 연결 해제(disconnect) 및 재접속 정상 동작
- [ ] **EMI 미설치 서버**: 서버에 EMI가 없을 때 클라이언트 단독 모드 진입 및 폴백 정상 동작
- [ ] **레시피 조회**: 아이템 용도/제작법 조회, 작업대 레시피 채우기 정상 동작
- [ ] **검색**: 이름, 모드, 툴팁 등 검색 필터 동작 및 결과 갱신 정상 동작
- [ ] **드래그 / BoM**: 즐겨찾기 드래그 앤 드롭, 제작 트리(Bill of Materials) 생성·탐색·고정 정상 동작
- [ ] **태그**: 태그 항목 표시, 태그 기반 레시피 및 검색 정상 동작
- [ ] **토스트**: EMI 토스트 알림(예: `DisabledToast` 등) 표시 및 종료 정상 동작
- [ ] **선택적 JEI 연동**: JEI가 함께 설치된 환경에서 플러그인/레시피 연동(JEMI) 충돌 없이 동작
