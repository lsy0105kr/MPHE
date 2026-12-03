# OpenFHE N-of-N CKKS fuzzy membership

12/04 중간 보고용 기준 구현을 N-of-N 다자간 CKKS로 확장한 단일 프로세스 실험이다. 회사 수 2, 3, 4를 선택할 수 있으며 모든 회사가 참여해야 공동 복호화가 완료된다. 회사별 템플릿 하나당 암호문 하나를 만들고, 질의별 암호문 하나를 모든 템플릿 비교에 재사용한다.

## 동작 흐름

1. A만 `KeyGen()`을 실행한다. 나머지 회사는 모두 같은 `pk_A`를 입력해 `MultipartyKeyGen(pk_A, false, true)`를 실행한다.
2. `pk_A`와 나머지 회사 공개키 기여분을 인접 쌍마다 `MultiAddPubKeys`로 합치는 균형 이진 트리로 결합한다. 각 기여분은 한 번만 들어가고, 홀수로 남은 노드는 다음 레벨로 이동한다. 컨텍스트와 공통 `a`를 확인한다. 비밀키 조각은 회사별로 보유하며 합산 비밀키를 만들지 않는다.
3. A의 기준 키 스위칭키와 슬롯 합산키를 만들고, 각 비-A 회사는 같은 기준 기여분에서 `MultiKeySwitchGen` 및 `MultiEvalSumKeyGen`을 실행한다. 각 기여분은 공개키와 같은 균형 결합 순서로 합산한다.
4. 완성된 공동 키 스위칭키를 모든 회사가 `MultiMultEvalKey`에 입력하고, 곱셈키 기여분도 균형 트리로 합친다. 최종 키 스위칭, 합산, 곱셈 평가키의 태그가 공동 공개키 태그와 같은지 확인한 후 등록한다.
5. 템플릿과 게이트 질의는 최종 공동 공개키로 암호화한다. 계산 서버는 `EvalInnerProduct(ctQuery, ctTemplate, 512)`를 실행한다.
6. A만 `MultipartyDecryptLead`, 나머지 회사는 `MultipartyDecryptMain`을 호출한다. 각 점수에 대해 회사별 부분 복호화 출력 N개를 OpenFHE 공식 `MultipartyDecryptFusion` API에 전달한다. Fusion API와 복호화 방식은 기존 공식 흐름 그대로다. 로컬 실험 코드에서 점수를 읽고 최고 점수가 0.7 이상이면 허용한다.

이 구현은 단일 C++ 프로세스에서 회사·게이트·계산 서버·실험 코드를 모의한다. 키 조각과 원본 벡터는 같은 프로세스 메모리에 있고, 복호화 점수와 FP64 점수를 실험 코드 및 표준 출력에 공개한다. 따라서 회사 간 네트워크 통신, 병렬 트리 실행, 실제 배포의 비밀 분리는 구현하거나 측정하지 않았다. 실제 얼굴 데이터, 여러 템플릿을 한 암호문에 넣는 최적화, 점수를 감추는 안전한 한 비트 출력, 부트스트래핑은 범위 밖이다.

## OpenFHE 및 CKKS 설정

API와 CMake 설정은 **OpenFHE v1.6.1** 기준이다. N-party 기여분 결합 순서는 해당 태그의 `threshold-fhe-5p.cpp`를 참고했다. 그 파일은 BFV 예제이므로 키 트리 패턴만 참고하고, CKKS 파라미터와 내적은 `threshold-fhe.cpp` 및 `inner-product.cpp` 예제를 따른다. [v1.6.1 threshold-fhe-5p.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe-5p.cpp) · [v1.6.1 threshold-fhe.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe.cpp) · [v1.6.1 inner-product.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/inner-product.cpp)

| 항목 | 값 |
| --- | --- |
| 슬롯 및 벡터 차원 | 512 |
| 곱셈 깊이 | 3 |
| 스케일링 모듈러스 | 50비트 |
| 보안 수준 | `HEStd_128_classic` |
| 링 차원 | OpenFHE 자동 선택; 실행에서 16,384 |
| 부트스트래핑 | 미사용 |
| 판정 임계값 | 0.7 |
| 허용 최대 절대 오차 | `1e-4` |

## 빌드 및 실행

설치된 OpenFHE가 CMake 검색 경로에 있는 경우 저장소 루트에서 실행한다.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 2
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 4
```

`--parties` 생략 시 2곳 실행과 동일하다. 2곳은 회사당 1개, 이어 회사당 16개(총 32개) 템플릿 실험을 수행한다. 3곳도 회사당 1개와 회사당 16개(총 48개)를 수행한다. 4곳은 공개키 트리 검증을 위해 회사당 1개(총 4개)로 실행한다. 잘못된 인수나 검증 실패는 0이 아닌 종료 코드를 반환한다.

별도 prefix에 설치된 경우 configure 명령에 `-DCMAKE_PREFIX_PATH=/path/to/openfhe-prefix`를 추가한다. 신규 설치가 필요하면 OpenFHE v1.6.1을 빌드해 prefix를 지정한다.

## 입력 및 검증

Walsh 패턴으로 서로 직교하는 512차원 단위벡터를 만든다. 각 회사의 첫 템플릿이 해당 회사 전용 질의와 내적 0.8을 갖고, 나머지 회사 템플릿과 미등록 질의의 내적은 0이다. 전용 질의는 `0.8 * 회사벡터 + 0.6 * 미등록벡터`이고 미등록 질의는 미등록벡터 자체다. 모든 템플릿 점수에 대해 CKKS 결과의 유한성과 FP64 대비 오차를 확인하고, FP64 점수가 해당 회사에서만 0.8인지도 검사한다. 각 전용 질의와 미등록 질의에 대해 두 판정 모두 기대값과 일치해야 한다.

## 실행 결과

Ubuntu/WSL의 OpenFHE 1.6.1 Release 빌드에서 `OMP_NUM_THREADS=2`로 실행했다. 모든 설정이 PASS했다. 아래 시간은 한 프로세스에서 순차 실행한 세부 구간의 실제 측정값이며, 네트워크 통신이나 병렬 트리 처리 시간으로 해석할 수 없다. `match_total_ms`는 모든 질의의 동형 매칭 시간 합, `joint_decrypt_total_ms`는 N개 부분 복호화와 공식 Fusion 및 점수 읽기 시간 합이다. 키 생성, 평가키 결합 및 템플릿·질의 암호화 시간은 이 두 구간에서 측정하지 않았다.

| 회사 수 | 템플릿 수 | 비교 수 | 판정 | 최대 절대 오차 | 매칭 합계 (ms) | 공동 복호화 합계 (ms) |
| ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 2 | 2 | 6 | 허용·허용·거절 | `2.58842e-12` | 352.355 | 161.331 |
| 2 | 32 | 96 | 허용·허용·거절 | `4.64217e-12` | 5253.248 | 2344.712 |
| 3 | 3 | 12 | 허용·허용·허용·거절 | `2.37202e-12` | 587.663 | 382.956 |
| 3 | 48 | 192 | 허용·허용·허용·거절 | `6.94887e-12` | 9179.860 | 5897.580 |
| 4 | 4 | 20 | 허용·허용·허용·허용·거절 | `6.78431e-12` | 1057.814 | 766.716 |

전용 질의의 FP64 최고 점수는 모두 `0.8`, CKKS 최고 점수는 `0.8` 근처였고 허용됐다. 각 미등록 점수의 FP64 최고값은 0(부동소수점 표현 오차 내), CKKS 잔차는 위 최대 오차 이내였고 거절됐다. 템플릿 2·32개, 3·48개 설정의 모든 점수에서 `1e-4` 허용치를 통과했다.

| 회사 수 | 공개키 결합 횟수 | 트리 레벨 수 |
| ---: | ---: | ---: |
| 2 | 1 | 1 |
| 3 | 2 | 2 |
| 4 | 3 | 2 |

3곳의 홀수 노드는 다음 레벨로 전달됐고, 4곳에서는 두 쌍을 먼저 결합한 뒤 마지막 레벨에서 합쳤다. 이 레벨 수는 트리 구조상의 단계이며 실행 시간은 위 단일 프로세스 매칭·복호화 측정과 구분된다. 전체 로그는 `build/mpckks-n2.log`, `build/mpckks-n3.log`, `build/mpckks-n4.log`에 남겼다.
