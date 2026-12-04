# MPHE: OpenFHE N-of-N CKKS fuzzy membership

12/04 중간 보고용 기준 구현과 ArcFace 비교 파이프라인을 포함한 연구용 프로토타입입니다. 현재 암호화 매칭 실행은 **OpenFHE v1.6.1, 단일 C++ 프로세스, N-of-N CKKS**입니다.

## 현재 구현 범위

- 회사 수 2·3·4의 공동 공개키와 평가키 생성, Walsh 벡터 기반 512D CKKS 매칭
- 템플릿당 암호문 1개, 질의 암호문 재사용, `EvalInnerProduct(..., 512)`
- FP64·단일키 CKKS·N-of-N CKKS 비교를 제공하는 `--benchmark`
- CPU InsightFace buffalo_sc를 이용한 실제 사진 임베딩 입력

**보안 범위:** 모든 회사가 복호화에 참여하고 Fusion으로 수치 점수를 복원합니다. 키 조각과 원본 벡터는 한 프로세스에 있습니다. 따라서 점수를 감춘 한 비트 출력, 2-of-3, 회사별 독립 프로세스, 승인된 전체 DB의 독립 재계산 검증은 구현되지 않았습니다. API 조사 및 향후 프로토콜 설계는 [threshold 출력과 DB 검증 메모](docs/threshold-output-and-db-validation.md)를 참고하세요. ArcFace 모델 준비, 매니페스트, 명령, 전체 측정값은 [ArcFace 재현·측정 기록](docs/arcface-benchmark.md)에 있습니다.

![현재 구현의 N-of-N CKKS 시나리오](docs/scenario.svg)

## 빌드 및 합성 실행

OpenFHE **v1.6.1**과 `nlohmann_json`이 필요합니다. 별도 OpenFHE prefix를 사용하면 CMake 명령에 `-DCMAKE_PREFIX_PATH=/path/to/openfhe-prefix`를 지정합니다.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 2
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 4
```

`--parties` 생략 시 2곳을 실행합니다. 2곳은 2개·32개, 3곳은 3개·48개, 4곳은 4개 템플릿으로 실행합니다. 점수는 터미널에 출력됩니다. 검증 실패나 잘못된 인수는 0이 아닌 종료 코드를 반환합니다.

## 암호화 흐름

1. A가 `KeyGen()`을 하고, 나머지 회사는 동일한 `pk_A`에 `MultipartyKeyGen(pk_A, false, true)`를 호출합니다.
2. 공개키 기여분을 균형 이진 트리로 결합하고 공통 `a`와 컨텍스트를 확인합니다. 합산 비밀키 객체는 만들지 않습니다.
3. 공동 키 스위칭·합산·곱셈 평가키 기여분을 결합하고 최종 키 태그를 검사합니다.
4. 등록 템플릿과 질의를 최종 공동 공개키로 암호화하고 CKKS 내적을 계산합니다.
5. 모든 회사의 부분 복호화 결과를 공식 `MultipartyDecryptFusion` API에 전달해 점수를 복원합니다. 최고 점수 0.7 이상이면 허용합니다.

N-party 트리 순서는 OpenFHE v1.6.1 [threshold-fhe-5p.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe-5p.cpp)를, CKKS 흐름은 [threshold-fhe.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe.cpp) 및 [inner-product.cpp](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/inner-product.cpp)를 참고했습니다. 5-party 파일은 BFV 예제이며 트리 결합 패턴만 참고했습니다.

| CKKS 설정 | 값 |
| --- | --- |
| 슬롯·벡터 차원 | 512 |
| 곱셈 깊이 / 스케일링 모듈러스 | 3 / 50비트 |
| 보안 수준 | `HEStd_128_classic` |
| 링 차원 | 16,384 |
| 부트스트래핑 | 미사용 |
| 합성 임계값 / 허용 오차 | 0.7 / `1e-4` |

## 합성 검증

512차원 Walsh 패턴으로 각 회사에만 매칭되는 질의와 미등록 질의를 만듭니다. 회사별 전용 질의의 FP64 점수는 0.8, 나머지 점수는 0이며 미등록 질의는 모두 0입니다. 각 점수의 CKKS 유한성과 FP64 절대 오차, FP64·CKKS 판정을 기대 결과와 비교합니다.

최근 실행한 명령은 `cmake --build build -j2`와 `OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3`입니다. 둘 다 성공했습니다. 3개 및 48개 템플릿 프로필의 모든 판정이 통과했고, 최대 절대 오차는 각각 `2.40293883491e-12`, `6.70955703456e-12`였습니다. 회사 전용 질의 허용과 미등록 질의 거절을 확인했습니다. 공개키 트리는 3곳에서 결합 2회·2레벨입니다.

과거 기록된 2·3·4곳 실행도 모두 통과했습니다. 공개키 트리 결합 횟수·레벨은 2곳 `1/1`, 3곳 `2/2`, 4곳 `3/2`였습니다. 해당 단일 프로세스 측정의 상세 점수, 오차, 구간별 시간은 [ArcFace 재현·측정 기록](docs/arcface-benchmark.md)에 있습니다. 네트워크 통신 시간이나 병렬 실행 성능은 측정하지 않았습니다.

## ArcFace 실행

실제 이미지 매니페스트 처리, buffalo_sc 준비, 재현 명령은 [ArcFace 문서](docs/arcface-benchmark.md)를 참조하세요. 기존 `--benchmark`와 ArcFace 추출 경로는 회귀 기준으로 보존합니다. 사진·모델·임베딩·원시 결과는 로컬 `local/` 아래에 두며 저장소에 포함하지 않습니다.
