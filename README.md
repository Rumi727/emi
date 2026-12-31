# EMI — Minecraft 26.4 / 26.4.1 독립 포트 (`26.4` 브랜치)

이 브랜치는 **Minecraft 26.4** 및 **Minecraft 26.4.1**(Fabric 및 NeoForge)을 대상으로 하는 난독화 해제(unobfuscated) 독립 EMI 포트입니다(`modId = emi`, 버전 `1.1.24-rumi.1`).

> 전체 브랜치 모델, 타깃 추가 절차, 런타임 검증 체크리스트는 [PORTING.md](./PORTING.md)를 참고하세요.

## 브랜치 모델

- `1.21`: 업스트림 `emilyploszaj/emi` `1.21.1` 원형 (`bb8caa4c`, JDK 21)
- `1.21.11`: Yarn 매핑 `1.21.11` 독립 루트 브랜치 (JDK 21, `versions/1.21.11.properties`)
- `26.4` *(현재 브랜치)*: 난독화 해제 `26.4` / `26.4.1` 독립 루트 브랜치 (JDK 25, `versions/26.4.properties`, `versions/26.4.1.properties`)

## 업스트림 출처 및 귀속

- **원본 모드:** Emily Ploszaj의 [EMI](https://github.com/emilyploszaj/emi) (`Copyright (c) 2022 Emi`, MIT 라이선스, [LICENSE](./LICENSE))
- **업스트림 리서치 참고**
  - 메인테이너 발언: [PR #1274 코멘트](https://github.com/emilyploszaj/emi/pull/1274#issuecomment-6434148722) (Yarn 유지 방향 및 `1.21.11` 우선 맥락), [Issue #785 코멘트](https://github.com/emilyploszaj/emi/issues/785#issuecomment-2480843191) (개발 리소스 제약)
  - 커뮤니티 보고: [PR #1169 코멘트](https://github.com/emilyploszaj/emi/pull/1169#issuecomment-4826652936), [Issue #1069 코멘트](https://github.com/emilyploszaj/emi/issues/1069#issuecomment-3566884906)
- **26.x 포트 기반 (`PF-EMI`)**
  - 저장소: Boston Studdard의 [PF-EMI](https://github.com/bostonstuddard/PF-EMI.git) (MIT 라이선스)
  - 기본 코드, Gradle 스크립트 및 `26.4.1` 프로파일 (`refs/heads/26.4.1` / `pf/26.4.1`): `4b4a6405f34954979f673dc976fd92e69ccce0e4`
  - `26.4` 타깃 프로파일 (`refs/heads/26.4` / `pf/26.4`): `588562b2dfac11ca8db0876ead6b14cfb94d21d2`
- **번역 리소스**
  - 업스트림 `1.21`에서 계승한 공통 번역 11개(`pl_pl.json` 포함)와 26.x용 로컬 번역(`en_us.json`, `ru_ru.json`, `zh_cn.json`)을 `xplat/src/main/resources/assets/emi/lang/`에 직접 포함합니다.
- **Gradle 래퍼**
  - 공식 Gradle `9.5.0` 래퍼 (`gradle/wrapper/gradle-wrapper.jar` SHA-256: `497c8c2a7e5031f6aa847f88104aa80a93532ec32ee17bdb8d1d2f67a194a9c7`, `gradle-9.5.0-bin.zip` SHA-256: `553c78f50dafcd54d65b9a444649057857469edf836431389695608536d6b746`).
- **제외 항목:** Forge 소스/빌드 파일, 호환되지 않는 업스트림 CI 워크플로, 배포 자격 증명/토큰, 사전 빌드 바이너리는 의도적으로 제외됩니다.

## PF-EMI 대비 변경 사항

원본 EMI의 범위를 복원하면서 26.x 호환성과 서버 미설치 클라이언트 폴백을 유지하기 위해 아래 항목을 정리했습니다.

- **PF 전용 디스커버리 플러그인 및 추가 카테고리 제거:** `EmiReloadManager`의 하드코딩된 `emi-discovery` 등록과 4개 PF 추가 카테고리(상태 효과, 마법 부여, 주민 직업, 주민 거래) 및 전용 클래스/믹신 접근자(`EmiDiscoveryPlugin`, `EmiVanillaDiscovery`, `EmiVillagerTradeRecipe`, `MobEffectEmiStack`, `MobEffectEmiStackSerializer`, `VillagerTradeAccessor`, `EmiRecipes` 필터 카운트 로그)를 제거했습니다.
- **하드코딩된 서드파티 모드 연동 제거:** 리플렉션 기반 Modest Meals / Modest Magic 연동 및 틱 폴링(`ModestMealsRecipes`, `ModestMagicRecipes` 및 `MinecraftClientMixin`, `VanillaPlugin`, `EmiVanillaRecipeRecovery` 훅)을 제거했습니다.
- **서버리스 폴백 및 바닐라 호환성 유지:** `EmiClientRecipeFallback`, `VanillaClientRecipeLoader`, `VanillaRecipeTags`, `EmiVanillaRecipeRecovery`, `ensureCompleteVanillaIndex`, 양조/연료/물약 화살/대장장이/JEMI 연동과 로더 훅을 유지합니다.
- **리로드 로그 수정:** `EmiReloadManager.reloadTags()`와 `EmiReloadManager.reloadRecipes()`의 뒤바뀐 동기화 로그 메시지를 바로잡았습니다.

## 타깃 선택 (`-PmcTarget`)

타깃별 버전 및 메타데이터 범위는 루트 `versions/<target>.properties`에 정의되며 [target.gradle](./target.gradle)이 구성 시점에 검증합니다.

| `-PmcTarget` | Minecraft | Fabric Loader | Fabric API | NeoForge | Pack Format |
| --- | --- | --- | --- | --- | --- |
| `26.4` | `26.4` | `0.20.1` | `0.169.2+26.4` (`>=0.169.2`) | `26.4.0.25-beta` (`[26.4.0.25-beta,)`) | `88` |
| `26.4.1` *(기본값)* | `26.4.1` | `0.20.1` | `0.170.0+26.4.1` (`>=0.170.0`) | `26.4.1.3-beta` (`[26.4.1.3-beta,)`) | `88` |

## 빌드 명령

저장소 루트에서 **Java 25**(`JAVA25_HOME` 또는 `JAVA_HOME`)로 실행합니다.

```bash
# 브랜치 내 타깃 확인
python3 tools/port.py list
python3 tools/port.py list --json

# Fabric + NeoForge 빌드 (기본 --loader both)
python3 tools/port.py build 26.4.1
python3 tools/port.py build 26.4 --loader fabric
python3 tools/port.py build 26.4 --loader neoforge

# 릴리스 버전 명명 (Git 커밋 해시 접미사 제외)
RELEASE=1 python3 tools/port.py build 26.4.1
RELEASE=1 python3 tools/port.py build 26.4

# 실행 계획만 확인 (--dry-run)
python3 tools/port.py build 26.4.1 --dry-run

# Gradle 래퍼 직접 실행
./gradlew printPortTarget
./gradlew -PmcTarget=26.4 printPortTarget
./gradlew -PmcTarget=26.4.1 build
```
