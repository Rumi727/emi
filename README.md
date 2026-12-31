# EMI — Minecraft 1.21.11 독립 Yarn 포트 (`1.21.11` 브랜치)

이 브랜치는 **Minecraft 1.21.11**(Fabric 및 NeoForge, `xplat`, `xplat:mojmap`)을 대상으로 하는 독립 Yarn 매핑 EMI 포트입니다. 모드 ID `emi`(버전 `1.1.23-rumi.1`)와 JEMI 컴파일을 유지합니다.

> 전체 브랜치 모델, 타깃 추가 절차, 런타임 검증 체크리스트는 [PORTING.md](./PORTING.md)를 참고하세요.

## 브랜치 모델

- `1.21`: 업스트림 `emilyploszaj/emi` `1.21.1` 원형 (`bb8caa4c`, JDK 21)
- `1.21.11` *(현재 브랜치)*: Yarn 매핑 `1.21.11` 독립 루트 브랜치 (JDK 21, `versions/1.21.11.properties`)
- `26.4`: 난독화 해제(unobfuscated) `26.4` / `26.4.1` 독립 루트 브랜치 (JDK 25, `versions/26.4.properties`, `versions/26.4.1.properties`)

## 업스트림 출처 및 귀속

- **원본 모드:** Emily Ploszaj의 [EMI](https://github.com/emilyploszaj/emi) (`Copyright (c) 2022 Emi`, MIT 라이선스, [LICENSE](./LICENSE))
- **업스트림 리서치 참고**
  - 메인테이너 발언: [PR #1274 코멘트](https://github.com/emilyploszaj/emi/pull/1274#issuecomment-6434148722) (Yarn 유지 방향 및 `1.21.11` 우선 맥락), [Issue #785 코멘트](https://github.com/emilyploszaj/emi/issues/785#issuecomment-2480843191) (개발 리소스 제약)
  - 커뮤니티 보고: [PR #1169 코멘트](https://github.com/emilyploszaj/emi/pull/1169#issuecomment-4826652936), [Issue #1069 코멘트](https://github.com/emilyploszaj/emi/issues/1069#issuecomment-3566884906)
- **`1.21.11` Yarn 포트 기반 (`upstream/pr-1169`)**
  - PR: `https://github.com/emilyploszaj/emi/pull/1169`
  - 커밋 SHA: `66f0c0becc5e63dad9725bb1877e01e12a4d627a` (merge-base with `upstream/1.21`: `7393225c8bd652348d648442c101179f4b65abba`)
- **`DisabledToast` 복원 (`pf/1.21.11`)**
  - 저장소: [PF-EMI](https://github.com/bostonstuddard/PF-EMI) (`1.21.11` 브랜치, MIT 라이선스)
  - 커밋 SHA: `66a83331bde58e6213288df7eb61de0f537d7e7f` (`xplat/src/main/java/dev/emi/emi/screen/DisabledToast.java` 반영)
- **출력 없는 레시피 트리 / 즐겨찾기 버튼 안전장치 (`upstream/1.21`)**
  - 커밋: `https://github.com/emilyploszaj/emi/commit/bb8caa4c6fc113df70a53717fd520c09786d2234` (PR #1287 / Issue #1286, `BoMScreen.java` 및 `RecipeDisplay.java` 반영)
- **번역 리소스**
  - 업스트림 `1.21`에서 계승한 번역 파일 13개(`pl_pl.json`, `ru_ru.json`, `zh_cn.json` 등)와 PR #1169(`1b388e79`)의 `1.21.2`–`1.21.11` 태그 번역 키 54개가 반영된 `en_us.json`을 `xplat/src/main/resources/assets/emi/lang/`에 직접 포함합니다.
- **Gradle 래퍼**
  - Gradle `8.14` (`gradle/wrapper/gradle-wrapper.jar` SHA-256: `d3b261c2820e9e3d8d639ed084900f11f4a86050a8f83342ade7b6bc9b0d2bdd`).

## 타깃 구성 및 빌드 명령

- 요구 JDK: **Java 21** (`JAVA21_HOME` 또는 `JAVA_HOME`)
- 타깃 선택: `-PmcTarget=<target>` (기본값: `1.21.11`, 프로파일: `versions/1.21.11.properties`, 검증: [target.gradle](./target.gradle))
- 산출물 경로: `<module>/build/<mcTarget>/libs/`

```bash
# 브랜치 내 타깃 확인
python3 tools/port.py list

# Fabric + NeoForge 빌드 (기본 --loader both)
python3 tools/port.py build 1.21.11
python3 tools/port.py build 1.21.11 --loader fabric
python3 tools/port.py build 1.21.11 --loader neoforge

# 릴리스 버전 명명 (-SNAPSHOT 제외)
RELEASE=1 python3 tools/port.py build 1.21.11

# 실행 계획만 확인 (--dry-run)
python3 tools/port.py build 1.21.11 --dry-run

# Gradle 래퍼 직접 실행
./gradlew build -PmcTarget=1.21.11
./gradlew :xplat:mojmap:build -PmcTarget=1.21.11
```

## 알려진 PR #1169 제약 사항

업스트림 PR #1169(`66f0c0becc5e63dad9725bb1877e01e12a4d627a`)에서 계승된 제약 사항입니다.

1. **StackBatcher 비활성화 (`73bc0d6b`)**: `1.21.11` 렌더링 파이프라인 변경으로 배칭이 임시 비활성화되어 있습니다.
2. **태그 커스텀 아이콘 모델 비활성화 (`6010bb14`)**: 태그 스택의 커스텀 baked model 아이콘이 임시 비활성화되어 있습니다.
3. **`EmiDrawContext` 레거시 GL 상태 헬퍼 (`73bc0d6b`)**: `enableDepthTest`, `disableDepthTest`, `enableBlend`, `disableBlend`, `resetColor`, `setColor`는 `RenderSystem` / `RenderPipelines` 변경으로 현재 no-op입니다.
4. **Forge 미지원**: `fabric`, `neoforge`, `xplat`, `xplat:mojmap`만 포함됩니다.
5. **NeoForge `sourcesJar` JEMI 제외**: `neoforge/build.gradle`에 업스트림의 `exclude 'dev/emi/emi/jemi/**'` 우회가 유지됩니다.
