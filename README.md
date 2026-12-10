# MPHE · 다자간 fuzzy 멤버십 데모

2026-2학기 현대암호학 개론 텀 프로젝트 *Multi-Party Fuzzy Membership Testing with Leveled-CKKS* 의 시연 코드입니다(발표 2026-12-14).

- **MPC + HE = MPHE**: 여러 회사가 shared-a 방식으로 비밀키를 나눠 갖고, 아무도 전체 키를 갖지 않습니다.
- **근사 오차를 받아들일 수 있는 응용**: 얼굴 인증. CKKS의 작은 오차는 임계값 판정을 바꾸지 않습니다.

시나리오는 공유오피스입니다. 회사 A·B·C가 직원 얼굴 템플릿을 공동 공개키로 암호화해 Gate에 맡기고, 게이트 카메라에 찍힌 얼굴이 **세 회사 직원 중 누구 하나와라도** 일치하면 통과시킵니다. 회사들의 직원 합집합은 평문으로 만들어지지 않습니다.

![설정 패널, 실행 영역, 탭으로 나뉜 데모 화면](docs/images/demo-overview.png)

*가명 라벨로 등록한 37명에 대해 매칭한 화면. 문서용 캡처에서는 사진과 카메라 영상을 가렸습니다.*

## 실행

[준비](#준비)를 마친 뒤 WSL/Linux 터미널에서 실행합니다.

```bash
./demo.sh
```

회사 수(기본 3), 임계값(기본 0.5), 포트(기본 8765)를 물어본 뒤 빌드하고 서버를 띄웁니다. Windows Chrome/Edge에서 **http://localhost:8765** 를 엽니다. Ctrl+C로 종료합니다.

```bash
./demo.sh --non-interactive --parties 3 --threshold 0.5
./demo.sh --packing horizontal --query-mode plain   # 시작할 때 패킹과 질의 경로 지정
./demo.sh --non-interactive --check                  # 빌드·실행 없이 준비 상태만 확인
```

## 화면 구성

| 영역 | 내용 |
| --- | --- |
| 왼쪽 **설정** | 임계값, 패킹, 질의 경로, LFW·SOR 데이터 넣고 빼기, 로그 저장. 맨 위에 현재 상태 한 줄 요약 |
| 가운데 **실행** | 카메라, 등록, 매칭, 판정 결과와 핵심 숫자(질의 시간, 최종 오차, 인원, 결과 암호문 수) |
| 아래 **탭** | 프로토콜 / 성능 / 오차·진단 / 등록 관리 / 설정 메모 |

기본 흐름은 **카메라 시작 → 회사 선택 후 등록 → 매칭**입니다. 여러 명으로 시험하려면 설정 패널에서 LFW 인원을 넣으면 됩니다. 자세한 사용법은 [데모 가이드](docs/demo-guide.md)에 있습니다.

## 주요 기능

### 패킹 방식

등록 DB를 암호문에 담는 방식을 화면에서 바꿀 수 있습니다. 바꾸면 공동 키를 새로 만들고 등록을 다시 암호화합니다.

| 방식 | 배치 | 질의 연산 | 결과 암호문 |
| --- | --- | --- | --- |
| 없음 | 1명 = 암호문 1개 (512칸) | 곱 1회 + 회전 9회 | 인원수만큼 |
| 가로 | 16명 = 암호문 1개 (8192칸) | 블록마다 곱 1회 + 회전 9회 + 슬롯 마스크 | 인원수 / 16 |
| 세로 | 암호문 k = 전원의 k번째 좌표 (512개) | 스칼라 곱 512회 + 덧셈. 회전·키 스위칭 없음 | 1개 |

가로의 슬롯 마스크는 블록 합산 뒤 점수 칸 외에 남는 부분합이 복호화되지 않게 합니다. 세로는 평문 질의만 지원하고 최대 8,192명입니다.

### 질의 경로

- **평문 q × Enc(x)**: Gate가 카메라 임베딩을 암호화하지 않고 암호화된 DB에 곱합니다.
- **Enc(q) × Enc(x)**: 질의도 공동 공개키로 암호화합니다. 재선형화가 한 번 더 들어갑니다.

### 오차 누적 실측

매칭할 때마다 파이프라인을 한 단계씩 다시 실행하고, 각 단계의 암호문을 복호화해 같은 단계의 평문 값과 비교합니다. 각 줄은 그 단계까지의 **누적 오차**입니다.

![단계별 누적 오차 막대](docs/images/error-stages.png)

현재 회로는 곱셈이 한 번뿐이라 오차가 2⁻³⁷에서 2⁻³⁶ 정도로만 자라고, 판정 여유의 수십억분의 1입니다. OpenFHE의 공식 정밀도 추정치는 같은 탭의 "CKKS 정밀도 추정"에서 볼 수 있습니다([설명](docs/ckks-precision.md)).

### 프로토콜 보기

키 설정부터 Fusion까지 여섯 단계를 회사·Gate 관점으로 나눠 보여 줍니다. 실제 암호문 지문과 부분 복호화 조각 지문이 표시됩니다.

![프로토콜 탭](docs/images/protocol.png)

### 그 밖에

- **데이터셋**: LFW를 회사별 인원수로, SOR 연구실 사진을 팀별로 넣고 뺍니다.
- **로그 저장**: 설정, 등록(평문 미리보기·암호문 지문), 통신 내역, 점수, 단계별 시간과 오차를 Markdown 한 파일로 저장합니다.
- **속도 비교**: 같은 프레임에 대해 평문 FP64와 N-of-N CKKS의 시간을 나란히 보여 줍니다.

## 암호 경로

1. **키 설정**: A만 `KeyGen()`을 호출하고, 나머지 회사는 같은 `pk_A`로 `MultipartyKeyGen`을 호출합니다. 공개키, 곱셈 키, 합산 키(패킹 없음), 회전 키(가로)의 기여분을 균형 이진 트리로 결합합니다. 합산 비밀키는 만들지 않습니다.
2. **등록**: 각 회사가 자기 직원 템플릿만 공동 공개키로 암호화합니다.
3. **질의**: 선택한 패킹과 질의 경로에 따라 암호 상태에서 내적을 계산합니다.
4. **공동 복호화**: A는 `MultipartyDecryptLead`, 나머지는 `MultipartyDecryptMain`, Gate가 `MultipartyDecryptFusion`으로 결합합니다. N-of-N이라 모든 회사가 필요합니다.
5. **판정**: 복원한 점수의 최댓값이 임계값 이상이면 통과.

| 설정 | 값 |
| --- | --- |
| 라이브러리 | OpenFHE 1.6.1 |
| 임베딩 | ArcFace 512차원 단위벡터 (기본 모델 `buffalo_sc`) |
| 링 차원 / 보안 | 16384 / `HEStd_128_classic` |
| 곱셈 깊이 / 스케일 | 3 / 50비트 |
| 슬롯 | 512 (패킹 없음), 8192 (가로·세로) |
| 기본 임계값 | 0.5 (검증된 값이 아닌 임의의 실험 정책) |

## 측정 결과

`./bench/run.sh`로 재현합니다. 아래는 2026-12-10 측정(회사 3곳, 평문 질의, 5회 중앙값, CKKS core 시간)입니다. 전체 표는 [bench/RESULTS.md](bench/RESULTS.md)에 있습니다.

| 인원 | 없음 ms | 가로 ms | 세로 ms | 결과 암호문 (없음 / 가로 / 세로) |
| ---: | ---: | ---: | ---: | --- |
| 1 | 199 | 267 | 2,996 | 1 / 1 / 1 |
| 10 | 1,973 | 240 | 2,801 | 10 / 1 / 1 |
| 100 | 15,456 | 1,913 | 3,645 | 100 / 7 / 1 |

- **패킹 없음은 인원에 비례**하고, **가로는 그 1/8 수준**, **세로는 인원과 거의 무관**합니다. 100명 부근에서 세로가 가로를 따라잡기 시작합니다.
- **평문 질의의 이득은 작습니다.** 재선형화 한 번이 빠질 뿐이고, 시간의 대부분은 회전과 부분 복호화입니다.
- 모든 조합에서 평문 FP64와 판정이 일치했고 최대 오차는 10⁻¹¹ 수준입니다.

절대값은 장비 상태에 따라 크게 달라집니다. 같은 노트북에서 12월 9일과 10일 오전에는 패킹 없음이 1인당 약 100ms였고, 위 측정에서는 150~200ms였습니다. 방식 간 비율을 보는 용도로 쓰세요. 단일 프로세스 순차 실행이며 네트워크 비용은 포함하지 않습니다.

## 준비

검증 환경: Ubuntu 22.04 / WSL2, GCC 11.4, CMake 3.22, Python 3.10.

```bash
# 1. OpenFHE 1.6.1 과 nlohmann_json 을 프로젝트 안에 설치 (sudo 불필요)
P=$PWD/build/openfhe-install
git clone --depth 1 --branch v1.6.1 https://github.com/openfheorg/openfhe-development.git build/openfhe-src
cmake -S build/openfhe-src -B build/openfhe-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=$P \
  -DBUILD_UNITTESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF
cmake --build build/openfhe-build -j8 && cmake --install build/openfhe-build
git clone --depth 1 --branch v3.11.2 https://github.com/nlohmann/json.git build/nlohmann-src
cmake -S build/nlohmann-src -B build/nlohmann-build -DJSON_BuildTests=OFF -DCMAKE_INSTALL_PREFIX=$P
cmake --install build/nlohmann-build

# 2. Python 환경과 얼굴 모델
/usr/bin/python3.10 -m venv .venv
.venv/bin/pip install -r requirements-arcface-lock.txt
/usr/bin/python3.10 scripts/prepare_research_demo.py     # buffalo_sc 모델과 공개 데모 사진을 local/ 에 받음

# 3. 프로젝트 빌드
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=$P
cmake --build build --parallel 4
```

LFW를 쓰려면 한 번 받아 둡니다(약 180MB).

```bash
mkdir -p local/lfw && curl -L -o local/lfw/lfw.tgz https://ndownloader.figshare.com/files/5976018
tar xzf local/lfw/lfw.tgz -C local/lfw
```

InsightFace 사전학습 모델은 비상업 연구 전용입니다. 모델 세부와 ArcFace 벤치마크 기록은 [docs/arcface-benchmark.md](docs/arcface-benchmark.md)를 보세요.

## 검증

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v          # 22개
for t in tests/*.cjs; do node "$t"; done                      # 5개, Node 16 이상 필요

OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3                       # 합성 벡터 회귀
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 8 --threshold 0.7   # FP64 / 단일 키 / N-of-N
```

Python 테스트는 워커 재사용, 등록 추가·삭제, 재시작 복구, 임계값 변경, 실제 ArcFace 입력, 세 가지 패킹과 단계별 오차, 로그 생성을 다룹니다.

## 구현 범위와 한계

이 저장소는 **단일 프로세스 연구용 시뮬레이터**입니다.

- **점수가 공개됩니다.** 공동 복호화로 점수를 복원한 뒤 평문에서 임계값과 비교합니다. 암호 상태 비교와 1비트 출력은 아직 없습니다.
- **프로세스 격리가 없습니다.** C++ 워커 하나가 모든 비밀키 조각과 FP64 검증용 평문 벡터를 갖고, Python 서버가 등록 사진과 임베딩을 갖습니다. 화면의 역할 보기는 설명용이며 접근 제어가 아닙니다.
- **N-of-N만 지원합니다.** OpenFHE 1.6.1의 CKKS는 t-of-N을 지원하지 않습니다.
- 회사 가입·탈퇴 시 재키잉, 계산 무결성 검증, 부트스트래핑, 분산·네트워크 실행은 없습니다.
- 얼굴 사진, 모델, 임베딩, 키, 로그는 `local/`에만 두고 Git에 올리지 않습니다.

## 문서

- [데모 가이드](docs/demo-guide.md): 화면 사용법, 데이터셋, 패킹, 로그, 측정 범위
- [CKKS 정밀도와 오차 진단](docs/ckks-precision.md)
- [질의 latency 벤치마크](bench/README.md)
- [ArcFace 모델 준비와 벤치마크 기록](docs/arcface-benchmark.md)
- [1비트 출력과 DB 검증 설계 메모](docs/threshold-output-and-db-validation.md)
