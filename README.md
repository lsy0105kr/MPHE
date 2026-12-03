# OpenFHE 다자간 CKKS fuzzy membership

12/04 중간 보고용 기준 구현이다. 회사 A·B, 게이트, 계산 서버와 실험 코드를 하나의 C++ 프로세스에서 모의한다. 각 회사와 게이트는 최종 공동 공개키로 512차원 벡터를 암호화한다. 템플릿당 암호문 하나를 만들고, 게이트는 질의 프레임 하나를 암호화해 질의 내 모든 비교에 재사용한다.

1. A는 `KeyGen()`, B는 `MultipartyKeyGen(kpA.publicKey)`를 호출한다. B가 받은 `publicKey`가 최종 shared-a 공동 공개키이고 `secretKey`는 B의 조각이다. 비밀키 객체는 A와 B의 조각 두 개만 생성하며, 각 회사는 자기 조각으로 공동 평가키 생성과 부분 복호화에 참여한다.
2. 계산 서버는 공개 CKKS 컨텍스트, 공동 곱셈·슬롯 합산 평가키와 암호문으로 `EvalInnerProduct(..., 512)`를 수행한다.
3. A의 `MultipartyDecryptLead`와 B의 `MultipartyDecryptMain` 출력을 로컬 실험 코드가 `MultipartyDecryptFusion`으로 결합한다. 각 결과의 첫 슬롯을 읽어 최고 점수가 0.7 이상이면 허용한다. 동일 입력의 FP64 내적과 판정은 별도로 계산한다.

키 조각과 합성 원본 벡터는 모의 프로세스의 메모리에 있고, 모든 템플릿의 복호화 점수와 FP64 점수는 실험 코드와 표준 출력에 공개된다. 실제 얼굴 데이터, 템플릿 간 패킹, 점수를 감추는 안전한 한 비트 출력은 후속 작업이다.

## CKKS 설정

기준 릴리스는 **OpenFHE v1.6.1**이다. 키 라운드 및 부분 복호화는 해당 릴리스의 `RunCKKS()` 흐름을 사용한다. 내적 API와 CMake 패키지 설정도 같은 태그를 기준으로 확인했다. [릴리스](https://github.com/openfheorg/openfhe-development/releases/tag/v1.6.1) · [threshold-fhe.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe.cpp) · [inner-product.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/inner-product.cpp) · [CMakeLists.User.txt](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/CMakeLists.User.txt)

| 항목 | 값 |
| --- | --- |
| 슬롯 및 벡터 차원 | 512 |
| 곱셈 깊이 | 3 (내적당 암호문 곱셈 1회) |
| 스케일링 모듈러스 크기 | 50비트 |
| OpenFHE 보안 수준 | `HEStd_128_classic` |
| 링 차원 | OpenFHE 자동 선택. 실행 시작 시 출력 |
| 64비트 네이티브 빌드의 기타 기본값 | 첫 모듈러스 60비트, `FLEXIBLEAUTOEXT`, `HYBRID` 키 스위칭, `FIXED_NOISE_MULTIPARTY` |
| 부트스트래핑 | 미사용 |

## 빌드 및 실행

Ubuntu/WSL에서 C++17 컴파일러와 CMake가 필요하다. 설치된 OpenFHE가 기본 CMake 검색 경로에 있으면 저장소 루트에서 다음을 실행한다.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
OMP_NUM_THREADS=2 ./build/mpckks_membership
```

별도 위치에 설치되어 있다면 첫 명령에 `-DCMAKE_PREFIX_PATH=/path/to/openfhe-prefix`를 추가한다. `-DOpenFHE_DIR=/path/to/cmake-directory`에 `OpenFHEConfig.cmake`가 있는 디렉터리를 지정해도 된다.

신규 설치가 필요하면 v1.6.1을 작업 트리의 `build/` 아래에 설치할 수 있다.

```bash
git clone --depth 1 --branch v1.6.1 --recurse-submodules --shallow-submodules \
  https://github.com/openfheorg/openfhe-development.git build/openfhe-src
cmake -S build/openfhe-src -B build/openfhe-build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PWD/build/openfhe-install" \
  -DBUILD_UNITTESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF
cmake --build build/openfhe-build --parallel 4
cmake --install build/openfhe-build
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$PWD/build/openfhe-install"
cmake --build build --parallel 4
OMP_NUM_THREADS=2 ./build/mpckks_membership
```

## 실험 입력과 검증

Walsh 마스크 0, 1, 2로 각각 `vA`, `vB`, `vU`를 만든다. 512개 좌표는 모두 크기 `1/sqrt(512)`를 갖는다. `vA`와 `vB`를 하나씩 등록해서 세 질의를 검증한 뒤, 통과하면 마스크 3부터 32까지 회사당 15개씩 추가하고 같은 세 질의를 실행한다. 추가 템플릿은 `vA`, `vB`, `vU`에 모두 직교한다.

| 질의 | 기대 A1 점수 | 기대 B1 점수 | 기대 판정 |
| --- | ---: | ---: | --- |
| `0.8*vA + 0.6*vU` | 0.8 | 0 | 허용 |
| `0.8*vB + 0.6*vU` | 0 | 0.8 | 허용 |
| `vU` | 0 | 0 | 거절 |

템플릿마다 CKKS 점수가 유한하고 FP64 대비 절대 오차가 `1e-4` 이하인지 검사한다. FP64와 CKKS 판정이 모두 기대 판정과 일치해야 한다. 두 설정을 모두 통과하면 종료 코드 `0`, 검증 실패 또는 실행 오류가 있으면 `1`을 반환한다.

프로그램은 질의별 점수, 절대 오차, 판정, 암호문 매칭 시간과 공동 복호화 시간을 출력한다. `match_ms`는 질의에 대한 모든 동형 내적을, `joint_decrypt_ms`는 양사의 부분 복호화와 실험 코드의 결합 및 점수 읽기를 포함한다. 키 생성과 등록·질의 암호화는 두 시간 구간 밖에서 수행한다. 설정별 요약에는 세 질의의 시간 합계와 전 비교의 최대 절대 오차가 표시된다.

## 실행 결과

Ubuntu 22.04.5 WSL2에서 GCC 11.4, CMake 4.5.1, OpenFHE 1.6.1 공유 라이브러리, `OMP_NUM_THREADS=2`로 Release 빌드를 실행했다. OpenFHE는 링 차원 16,384를 선택했다. 두 설정에서 FP64와 CKKS 판정은 모두 허용·허용·거절이었고, 실행은 종료 코드 `0`을 반환했다.

| 템플릿 수 | 비교 수 | 최대 절대 오차 | 암호문 매칭 합계 (ms) | 공동 복호화 합계 (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 6 | `7.08811e-12` | 248.734 | 133.425 |
| 32 | 96 | `5.18321e-12` | 4209.781 | 1999.823 |

32개 설정에서 추가 템플릿 점수는 FP64에서 `[-5.42101e-17, 5.59448e-17]`, CKKS에서 `[-5.18321e-12, 4.51871e-12]` 범위였다. 이 실행의 개별 점수와 시간은 `build/mpckks-run.log`에 기록했다. 오차와 시간은 실행마다 달라질 수 있다.
