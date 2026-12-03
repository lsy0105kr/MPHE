# OpenFHE N-of-N CKKS fuzzy membership

12/04 중간 보고용 기준 구현을 N-of-N 다자간 CKKS로 확장한 단일 프로세스 실험이다. 회사 수 2, 3, 4를 선택할 수 있으며 모든 회사가 참여해야 공동 복호화가 완료된다. 회사별 템플릿 하나당 암호문 하나를 만들고, 질의별 암호문 하나를 모든 템플릿 비교에 재사용한다.

## 동작 흐름

1. A만 `KeyGen()`을 실행한다. 나머지 회사는 모두 같은 `pk_A`를 입력해 `MultipartyKeyGen(pk_A, false, true)`를 실행한다.
2. `pk_A`와 나머지 회사 공개키 기여분을 인접 쌍마다 `MultiAddPubKeys`로 합치는 균형 이진 트리로 결합한다. 각 기여분은 한 번만 들어가고, 홀수로 남은 노드는 다음 레벨로 이동한다. 컨텍스트와 공통 `a`를 확인한다. 비밀키 조각은 회사별로 보유하며 합산 비밀키를 만들지 않는다.
3. A의 기준 키 스위칭키와 슬롯 합산키를 만들고, 각 비-A 회사는 같은 기준 기여분에서 `MultiKeySwitchGen` 및 `MultiEvalSumKeyGen`을 실행한다. 각 기여분은 공개키와 같은 균형 결합 순서로 합산한다.
4. 완성된 공동 키 스위칭키를 모든 회사가 `MultiMultEvalKey`에 입력하고, 곱셈키 기여분도 균형 트리로 합친다. 최종 키 스위칭, 합산, 곱셈 평가키의 태그가 공동 공개키 태그와 같은지 확인한 후 등록한다.
5. 템플릿과 게이트 질의는 최종 공동 공개키로 암호화한다. 계산 서버는 `EvalInnerProduct(ctQuery, ctTemplate, 512)`를 실행한다.
6. A만 `MultipartyDecryptLead`, 나머지 회사는 `MultipartyDecryptMain`을 호출한다. 각 점수에 대해 회사별 부분 복호화 출력 N개를 OpenFHE 공식 `MultipartyDecryptFusion` API에 전달한다. Fusion API와 복호화 방식은 기존 공식 흐름 그대로다. 로컬 실험 코드에서 점수를 읽고 최고 점수가 0.7 이상이면 허용한다.

이 구현은 단일 C++ 프로세스에서 회사·게이트·계산 서버·실험 코드를 모의한다. 키 조각과 원본 벡터는 같은 프로세스 메모리에 있고, 복호화 점수와 FP64 점수를 실험 코드 및 표준 출력에 공개한다. 따라서 회사 간 네트워크 통신, 병렬 트리 실행, 실제 배포의 비밀 분리는 구현하거나 측정하지 않았다. 아래의 기존 합성 실행 설명과 과거 결과는 유지한다. 실제 얼굴 입력과 새 비교 실험은 문서 후반의 2026-12-03 확장 절에 있다. 여러 템플릿을 한 암호문에 넣는 최적화와 안전한 한 비트 출력은 아직 구현되지 않았다.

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

## 2026-12-03 확장: ArcFace 입력과 비교 기준선 (이번 세션 범위 1·2)

기존 `--parties 2/3/4` 실행은 유지한다. 추가한 `--benchmark`는 동일한 정규화 임베딩과 명시적인 `--threshold`로 FP64, 단일키 CKKS, 기존 shared-a N-of-N CKKS를 순서대로 실행한다. 각 모드에서 등록·질의를 모두 그 모드의 공개키로 암호화하고 동일한 `EvalInnerProduct(..., 512)`를 사용한다. 단일키는 비교용이며 다자간 키를 모으거나 합산 비밀키를 만드는 데 사용하지 않는다. CKKS 파라미터는 위 표와 같고 링 차원 16,384를 재확인했다.

**위협 모델과 제한:** 이 경로는 평문 임베딩을 읽고 점수를 복호화·기록하는 단일 프로세스 기준 실험이다. 회사별 소유권과 입력은 구별하지만 독립 회사 프로세스의 비밀 격리는 제공하지 않는다. Gate의 최종 한 비트 인터페이스가 아니며, 모든 N개 비밀키 조각이 필요하다. C 오프라인, 실제 2-of-3, 점수를 숨기는 출력, 승인된 전체 DB 계산 검증, Gate 일탈 및 Gate+회사 한 곳 공모 저항성은 구현하지 않았다. 3·4번과 HyDia/CryptoMask/CKKS 출력 보안/Threshold MHE/PELTA 참고 자료는 후속 프로토콜 검토의 맥락이다. DB 해시나 stdout 비트로 그 기능을 대체하지 않았다.

### 환경과 모델 준비

실제 검증 환경은 Ubuntu 22.04/WSL2 x86-64, Linux 6.6.114.1, Intel Core Ultra 7 258V(논리 CPU 8), GCC 11.4.0, OpenFHE **1.6.1**, Python **3.10**이다. CMake에서 OpenFHE 버전을 정확히 고정하며 `nlohmann_json >= 3.2.0`도 필요하다(검증 버전 3.11.2, Ubuntu 패키지 `nlohmann-json3-dev`).

```bash
/usr/bin/python3.10 -m venv .venv
.venv/bin/pip install -r requirements-arcface.txt
# 전체 전이 의존성까지 이 실행 환경과 고정하려면 대신:
# .venv/bin/pip install -r requirements-arcface-lock.txt
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="$PWD/build/openfhe-install"
cmake --build build --parallel 4
mkdir -p local/results
```

`build/openfhe-install`은 이번 환경에 이미 설치돼 있던 prefix이다. 다른 설치에서는 자신의 OpenFHE 1.6.1 prefix로 바꾼다. 핵심 Python 검증 버전은 `insightface==0.7.3`, `onnxruntime==1.20.1`(CPU), `onnx==1.17.0`, `numpy==1.26.4`, `opencv-python-headless==4.10.0.84`이며 전체 버전은 lock 파일에 있다.

모델은 공식 **buffalo_sc** 팩: SCRFD `det_500m.onnx` 검출기와 ArcFace 계열 MobileFaceNet `w600k_mbf.onnx`(WebFace600K, 512D) 인식기이다. 검출 임계값 0.5, 검출 크기 640×640, 5점 랜드마크 정렬(`norm_crop`, 112×112) 후 인식한다. ONNX Runtime의 `CPUExecutionProvider`만 지정하고 intra/inter-op 스레드를 2/1로 고정했다. 출력은 FP64로 변환해 L2 정규화한다.

[공식 0.7 모델 안내 및 이용 조건](https://github.com/deepinsight/insightface/blob/v0.7/python-package/README.md)에 따르면 코드는 MIT지만 제공된 사전학습 모델은 자동·수동 다운로드 모두 **비상업적 연구 전용**이다. 공유오피스 상용 배포 권한을 의미하지 않는다. [공식 ArcFace ONNX 정렬 구현](https://github.com/deepinsight/insightface/blob/v0.7/python-package/insightface/model_zoo/arcface_onnx.py)을 사용한다. 가중치는 Git에 넣지 않는다.

```bash
# 공식 release의 buffalo_sc.zip을 local/로 받아 ONNX를 local/models/buffalo_sc/에 푼다.
# 아래 스크립트는 다음 절의 출처가 확인된 연구 데모 사진도 함께 준비한다.
/usr/bin/python3.10 scripts/prepare_research_demo.py
```

공식 모델 다운로드 URL은 `https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip`이다. 자기 이미지 사용 시 zip을 직접 같은 디렉터리에 풀어도 된다. 추출기는 모델이 없으면 실패하며 자동 다운로드하지 않는다. 실제 확인한 모델 SHA-256:

- `det_500m.onnx`: `5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a`
- `w600k_mbf.onnx`: `9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f`

### 매니페스트와 실제 얼굴 실행

[`examples/manifest.json`](examples/manifest.json)은 A·B·C별 등록과 등록자/미등록자 질의의 전체 예시다. `image`는 매니페스트 파일 위치 기준 상대 경로 또는 절대 경로다. 각 항목에 고유 `id`, 동일 인물을 나타내는 `person`, 이용 권한 또는 출처를 나타내는 `source`가 필요하다. 등록에는 `company`, 질의에는 불리언 `registered`를 넣는다. `registered`는 평가 라벨이며 임계값에서 반드시 허용된다는 뜻이 아니다. 최소 예시는 다음과 같다.

```json
{
  "companies": ["A", "B", "C"],
  "enrollments": [
    {"id":"a1", "company":"A", "person":"p1", "image":"images/p1-enroll.jpg", "source":"사용자가 허가한 연구 이미지"}
  ],
  "queries": [
    {"id":"q1", "person":"p1", "image":"images/p1-other.jpg", "registered":true, "source":"별도 촬영, 연구 허가"},
    {"id":"q2", "person":"visitor", "image":"images/visitor.jpg", "registered":false, "source":"연구 허가"}
  ]
}
```

회사별 등록이 아직 없어도 회사 ID를 선언할 수 있다. 전체 예시와 실제 데모는 A·B·C에 각 1개 등록한다. 추출기는 알려지지 않은 회사, 중복 ID, 없는 파일, 출처 누락, 등록 인물 라벨 충돌, 등록과 바이트가 같은 질의 이미지를 거절한다. 등록자 질의와 미등록자 질의를 모두 요구한다. 인물 라벨과 권한 기재의 진실성, 같은 사진을 재인코딩한 경우의 중복 여부는 실험 작성자가 확인해야 한다.

얼굴이 없거나 여러 개면 **파일 경로와 검출 수를 명시하여 실패**한다. 가장 큰 얼굴 하나를 임의로 선택하지 않는다. 추출과 C++ 로더 모두 512차원·유한값·단위 노름을 확인하며, C++의 노름 허용치는 `1e-5`다. JSON의 NaN/Infinity도 입력으로 허용하지 않는다. 출력 파일이 이미 있으면 덮어쓰지 않으므로 재실행에는 새 출력 이름을 쓴다.

실제 실행한 데모는 다음 사진을 원본 그대로 다운로드해 사용했다(검출·정렬은 메모리에서 수행). 실험용 회사 배정은 A=Obama(2012), B=Biden, C=Trump이며 실제 소속을 뜻하지 않는다. 등록자 질의는 Obama의 별도 2009년 사진, 미등록자는 Bush다.

| 이미지 | 저작자·이용 근거 |
| --- | --- |
| [Obama 2012](https://commons.wikimedia.org/wiki/File:President_Barack_Obama.jpg) | Pete Souza, 미국 연방정부 업무 저작물, public domain |
| [Biden 2021](https://commons.wikimedia.org/wiki/File:Joe_Biden_presidential_portrait.jpg) | Adam Schultz, 미국 연방정부 업무 저작물, public domain |
| [Trump 2017](https://commons.wikimedia.org/wiki/File:Donald_Trump_official_portrait.jpg) | Shealah Craighead, 미국 연방정부 업무 저작물, public domain |
| [Obama 2009](https://commons.wikimedia.org/wiki/File:Official_portrait_of_Barack_Obama.jpg) | Pete Souza, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), 원본 다운로드 후 실험에서 정렬·임베딩 추출 |
| [Bush 2003](https://commons.wikimedia.org/wiki/File:George-W-Bush.jpeg) | Eric Draper, 미국 연방정부 업무 저작물, public domain |

사진과 모델의 로컬 해시는 `local/asset-sha256.json`, 추출 패키지 버전과 모델 해시 및 이미지 해시는 임베딩 JSON에 기록한다. 임의 벡터를 실제 ArcFace 결과로 사용하지 않았다.

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python scripts/embed_manifest.py local/demo-manifest.json \
  --model-root local --output local/demo.embeddings.json \
  > local/results/extraction.log 2>&1
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 3 \
  --threshold 0.5 --input local/demo.embeddings.json \
  --output local/results/arcface-n3.results.json > local/results/arcface-n3.log
# 같은 전체 갤러리를 A·B에 순환 배분하는 비용 실험(실제 소유권 이전 프로토콜 아님)
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 2 \
  --threshold 0.5 --input local/demo.embeddings.json --redistribute \
  --output local/results/arcface-n2.results.json > local/results/arcface-n2.log
```

`--redistribute`가 없으면 `--parties`와 원래 회사 수가 같아야 한다. 이 옵션은 **갤러리나 질의를 바꾸지 않고 소유자 인덱스만** 순환 재배분하며 원본 회사 ID도 검증한다. 결과 JSON의 `owners`에서 배분을 확인할 수 있다. ArcFace 데모 임계값 **0.5는 임의의 실험 정책**으로, 실제 출입 환경에서 검증된 임계값이 아니다. 합성 기본값 0.7도 실제 ArcFace에 검증된 임계값으로 취급하지 않는다. 검출기의 0.5는 매칭 임계값과 별개다.

### 합성 회귀와 경계 질의 재현

```bash
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 2 > local/results/legacy-n2.log
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3 > local/results/legacy-n3.log
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 4 > local/results/legacy-n4.log
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 2 \
  --threshold 0.7 --output local/results/synthetic-n2.results.json > local/results/synthetic-n2.log
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 3 \
  --threshold 0.7 --output local/results/synthetic-n3.results.json > local/results/synthetic-n3.log
.venv/bin/python -m unittest discover -s tests -p test_inputs.py -v
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -p test_real_arcface.py -v
```

합성 비교의 갤러리는 회사 수와 무관하게 같은 Walsh 템플릿 6개다. 질의 4개는 임계값 `-1e-6`, `+1e-6`에 해당하는 최고 점수와 0.8 등록 유사 질의, 0 미등록 질의다. 경계 벡터는 `s*t + sqrt(1-s*s)*u`로 생성한다. 이 합성 옵션은 경계 생성 때문에 `1e-6 < threshold < 1-1e-6`을 요구한다. 실제 ArcFace 입력의 임계값은 `[-1,1]`에서 선택한다. 비교 실행에서는 항상 `--threshold`가 필수다.

테스트는 매니페스트 검증 5개와 C++ 잘못된 입력 검증 1개(차원·노름·알 수 없는 회사·노름 계산 overflow)를 통과했다. 실제 ONNX 통합 테스트는 검은 이미지의 얼굴 0개와 같은 공개 사진 두 장을 옆으로 붙인 이미지의 얼굴 2개를 검출하고 각각 실패하며 출력 파일을 만들지 않음을 확인했다. 이 실패 테스트의 합성 이미지는 인식 성공 결과에 포함하지 않았다.

### 실제 측정 (이 세션)

아래는 한 번의 로컬 순차 실행이다. 키·암호화가 무작위이므로 오차와 시간은 재실행 때 달라진다. 네트워크 실행은 없으며 지연·통신 시간이나 통신량을 측정했다고 주장하지 않는다. 직렬화는 OpenFHE binary archive를 메모리에서 만들었을 때의 바이트 수이며, 컨텍스트 등의 archive 메타데이터를 포함한다. 키 설정에는 컨텍스트·공개키·평가키 생성/결합을 포함한다. 암호화 시간에는 인코딩을 포함하고 직렬화 시간은 표의 계산 시간에 포함하지 않는다. 부분 복호화 시간은 전체 질의·템플릿·모든 회사의 순차 합계다. 결합 시간은 Fusion과 점수 읽기(단일키에서는 일반 Decrypt와 점수 읽기)를 포함한다. FP64 시간은 전체 내적 한 번의 합계이며 얼굴 추출 시간을 포함하지 않는다.

| 입력 | 회사 수 | 모드 | 최대 절대 오차 | 판정 불일치 | 키 설정 ms | 등록 암호화 ms | 질의 암호화 ms | 매칭 ms | 부분 복호화 ms | 결합/복호화 ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 합성 6등록/4질의 | 2 | 단일키 | 3.096e-12 | 0 | 178.297 | 53.165 | 29.330 | 1076.647 | 0.000 | 140.663 |
| 합성 6등록/4질의 | 2 | N-of-N | 4.750e-12 | 0 | 255.129 | 41.740 | 32.147 | 1002.174 | 364.138 | 127.551 |
| 합성 6등록/4질의 | 3 | 단일키 | 3.330e-12 | 0 | 155.287 | 36.607 | 25.157 | 932.472 | 0.000 | 127.378 |
| 합성 6등록/4질의 | 3 | N-of-N | 6.072e-12 | 0 | 369.821 | 37.192 | 27.122 | 1035.475 | 544.494 | 137.266 |
| ArcFace 3등록/2질의 | 2 | 단일키 | 1.486e-12 | 0 | 163.815 | 19.756 | 13.560 | 296.234 | 0.000 | 35.568 |
| ArcFace 3등록/2질의 | 2 | N-of-N | 3.755e-12 | 0 | 245.081 | 20.159 | 15.027 | 309.315 | 85.489 | 33.828 |
| ArcFace 3등록/2질의 | 3 | 단일키 | 1.150e-12 | 0 | 185.246 | 26.171 | 18.969 | 481.631 | 0.000 | 47.776 |
| ArcFace 3등록/2질의 | 3 | N-of-N | 2.889e-12 | 0 | 373.011 | 24.227 | 16.201 | 338.064 | 142.877 | 33.172 |

FP64 전체 내적 시간(ms): synthetic-n2=0.005616, synthetic-n3=0.006512, arcface-n2=0.001759, arcface-n3=0.001912. 모든 비교 실행이 PASS(오차 ≤ `1e-4`, 판정 불일치 0)했다.

| 입력 | 회사 수 | 모드 | 공개키 bytes | 평가키 bytes | 등록 bytes | 질의 bytes | 매칭 결과 bytes | 부분 복호화 bytes |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 합성 | 2 | 단일키 | 1311903 | 58740006 | 7871682 | 5247788 | 25197336 | 0 |
| 합성 | 2 | N-of-N | 1311871 | 58739494 | 7871490 | 5247660 | 25196568 | 25220016 |
| 합성 | 3 | 단일키 | 1311903 | 58740006 | 7871682 | 5247788 | 25197336 | 0 |
| 합성 | 3 | N-of-N | 1311871 | 58739494 | 7871490 | 5247660 | 25196568 | 37830024 |
| ArcFace | 2 | 단일키 | 1311903 | 58740006 | 3935841 | 2623894 | 6299334 | 0 |
| ArcFace | 2 | N-of-N | 1311871 | 58739494 | 3935745 | 2623830 | 6299142 | 6305004 |
| ArcFace | 3 | 단일키 | 1311903 | 58740006 | 3935841 | 2623894 | 6299334 | 0 |
| ArcFace | 3 | N-of-N | 1311871 | 58739494 | 3935745 | 2623830 | 6299142 | 9457506 |

공개키·평가키는 완성된 키의 archive 크기만 센다. 키 설정 기여분 전송이나 프로토콜 전체 네트워크 바이트가 아니다. 부분 복호화 바이트는 모든 회사의 모든 결과에 대한 archive 합계다. 단일키에는 부분 복호화가 없어 0이다. 소규모 단발 측정이므로 모드 간 시간 차이를 일반적인 성능 우열로 해석하지 않는다.

질의별 기록(모든 회사 수·모드에서 FP64 판정과 일치):

| 입력/질의 | FP64 최고 점수 | 최고 점수 − 임계값 | 판정 |
| --- | ---: | ---: | --- |
| synthetic-fixed-gallery/boundary-below | 0.699999000000 | -1.0000000048e-06 | 거부 |
| synthetic-fixed-gallery/boundary-above | 0.700001000000 | 9.99999996254e-07 | 허용 |
| synthetic-fixed-gallery/enrolled-like | 0.800000000000 | 0.1 | 허용 |
| synthetic-fixed-gallery/unregistered | 0.000000000000 | -0.7 | 거부 |
| arcface/registered-other-photo | 0.743045479013 | 0.243045479013 | 허용 |
| arcface/unregistered-person | 0.206850296013 | -0.293149703987 | 거부 |

결과 JSON에는 질의별 FP64/CKKS 최고 점수, 부호 있는 임계값 간격 `margin`, 모든 템플릿의 점수, 최대 절대 오차, `decision_mismatch`가 포함된다. `registered_label`도 별도로 보존한다. `passed`는 FP64 대비 수치·판정 일치 검증이며 생체 인식의 FAR/FRR 검증이 아니다. 위 소규모 공개 인물 사진은 파이프라인 동작만 확인하며 배포 정확도나 보안성을 평가하지 않는다.

기존 합성 경로도 이번 바이너리로 모두 재실행해 통과했다. 과거 표와 구분한 이번 측정은 다음과 같다.

| 회사 수 | 템플릿 수 | 비교 수 | 최대 절대 오차 | 매칭 ms | 공동 복호화 ms | 결과 |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2 | 2 | 6 | 1.36606955366e-12 | 319.634913 | 145.34854 | PASS |
| 2 | 32 | 96 | 5.33751232555e-12 | 5271.639355 | 2367.210987 | PASS |
| 3 | 3 | 12 | 4.24027479795e-12 | 602.536796 | 361.750486 | PASS |
| 3 | 48 | 192 | 6.63553150391e-12 | 10310.431141 | 6450.906467 | PASS |
| 4 | 4 | 20 | 5.71533456826e-12 | 1027.695326 | 836.805144 | PASS |

### 로컬 데이터와 남은 작업

`local/`, `.venv/`, `build/`, `data/`, `keys/`, `results/`, 이미지 확장자, ONNX/zip, `*.embeddings.json`, `*.results.json`, 로그 등을 `.gitignore`에서 제외했다. 실제 사진, 평문 임베딩, 원시 점수 로그·결과는 `local/`에만 있으며 Git 추적 대상이 아니다. 평문 임베딩 파일은 생성 시 권한 0600으로 쓴다. 키는 메모리에만 생성하며 저장하지 않는다. 사용자 입력과 결과는 이 제외 디렉터리에 보관한다. README에는 요청한 재현 명령과 선별한 측정 요약만 기록한다. `.gitignore`는 접근 제어·암호화 저장이나 `git add -f` 차단 수단은 아니다.

추출 실패 시 신규 임베딩 출력 파일은 생성하지 않는다. 로그의 이미지 파일명과 결과 JSON의 인물 라벨·점수도 민감할 수 있으므로 로컬 연구용으로 관리한다. 출력 임베딩 JSON의 `source_kind`/모델 해시는 실험 출처 기록이며 암호학적인 모델 실행 증명은 아니다.

이번 범위 1·2의 실제 모델 추출, C++ 암호화 매칭, FP64/단일키/N-of-N 비교, 단계별 비용, 같은 갤러리 2/3회사 배분, 경계·입력 실패·기존 2/3/4회사 회귀 검증을 완료했다. 아직 실제 직원 데이터의 임계값 보정·FAR/FRR 측정, 독립 프로세스와 네트워크 성능 검증은 하지 않았다. 3·4번을 위한 이번 API 조사는 [threshold output and DB validation 설계 메모](docs/threshold-output-and-db-validation.md)에 기록했다. OpenFHE v1.6.1 CKKS의 현재 API로는 안전한 한 비트 출력이나 2-of-3 임계 복호화를 구현할 수 없음을 확인했으며, 이를 제공한다고 주장하는 코드는 추가하지 않았다. 기존 회귀 경로는 수정하지 않았다.
