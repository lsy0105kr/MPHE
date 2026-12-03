# OpenFHE 다자간 CKKS fuzzy membership 구현

현재 저장소에 C++와 OpenFHE로 12/04 중간 보고용 기준 구현을 추가해줘.
계획을 설명한 뒤 멈추지 말고 소스와 빌드 설정을 작성하고 실제 빌드·실행까지 진행해줘.

## 1. 저장소와 환경

적용되는 AGENTS.md, README, CMake 설정, git status를 먼저 확인하고 기존 사용자 변경을 보존해줘.
WSL Ubuntu/Linux에서 빌드하고, 기존에 설치됐거나 프로젝트에서 고정한 OpenFHE 버전을 우선 사용해줘.
OpenFHE를 찾지 못하면 설치 위치와 CMake 패키지 설정을 확인해줘. 버전을 새로 선택하면 공식 릴리스 태그를 기록해줘.
의존성 확보가 막히면 가능한 소스·빌드 설정을 작성하고, 실패한 명령과 오류, 재현 방법을 남겨줘.

## 2. 구현 범위와 순서

회사 A·B, 게이트, 계산 서버, 실험 코드의 역할을 단일 C++ 프로세스에서 모의해줘.
회사 2곳, 512차원 단위벡터, 질의당 프레임 1개로 시작해줘.
템플릿은 회사당 1개로 먼저 동작시키고, 이후 회사당 16개로 늘려줘.
템플릿당 암호문 하나를 만들고, 질의 암호문 하나를 모든 템플릿 비교에 재사용해줘.

1. OpenFHE 공식 threshold-fhe.cpp의 RunCKKS()를 참고해 A는 KeyGen(), B는 MultipartyKeyGen(kpA.publicKey)로 shared-a 공동 공개키를 생성해줘. 최종 공개키는 kpB.publicKey이고 kpB.secretKey는 B의 조각이야. 합산 비밀키 객체를 만들지 말아줘.
2. 공식 예제의 흐름대로 공동 곱셈키와 512개 슬롯 합산에 필요한 공동 평가키를 생성해 등록해줘. 보안 수준 설정을 비활성화하지 말아줘.
3. 등록 벡터와 질의 벡터 모두 최종 공동 공개키로 암호화해줘. 계산 서버는 암호문과 공개 평가에 필요한 정보만 받아 EvalInnerProduct(ctQuery, ctTemplate, 512)로 내적을 계산해줘. 설치 버전에 따라 EvalMult와 EvalSum을 조합해도 돼.
4. A의 MultipartyDecryptLead와 B의 MultipartyDecryptMain 결과를 실험 코드에서 MultipartyDecryptFusion으로 결합해줘. 결과 슬롯의 점수를 읽고, 전체 최고 점수가 임계값 이상이면 허용해줘. 같은 입력에서 FP64 기준 결과도 독립적으로 계산해줘.

이번 구현은 부트스트래핑 없이 실행하며, 로컬 실험 코드가 점수를 복호화해 판정해.
실제 얼굴 데이터, 여러 템플릿을 한 암호문에 넣는 최적화, 안전한 한 비트 출력은 후속 작업이야.
README에 단일 프로세스 모의와 점수 공개 범위를 적어줘.

공식 참고 소스:
https://github.com/openfheorg/openfhe-development/blob/main/src/pke/examples/threshold-fhe.cpp
https://github.com/openfheorg/openfhe-development/blob/main/src/pke/examples/inner-product.cpp
실제로 사용하는 릴리스의 소스를 기준으로 API와 빌드 설정을 확인해줘.

## 3. 검증과 결과 기록

512개 좌표를 모두 쓰는 직교 단위벡터 vA, vB, vU를 만들어줘.
예를 들어 512개 좌표에 각각 [+1], [+1,-1], [+1,+1,-1,-1] 패턴을 반복한 뒤 sqrt(512)로 나누면 돼.
A는 vA, B는 vB를 등록해. 임계값은 0.7로 두고 다음 세 질의를 실행해줘.

- 0.8*vA + 0.6*vU → A 점수 0.8, B 점수 0 → 허용
- 0.8*vB + 0.6*vU → A 점수 0, B 점수 0.8 → 허용
- vU → 두 점수 모두 0 → 거절

모든 템플릿에 대해 CKKS 점수가 유한하고 FP64 대비 절대 오차가 1e-4 이하인지 확인해줘.
두 방식의 판정이 기대 판정과 일치해야 하고, 검증 실패 시 0 이외의 종료 코드를 반환해줘.
템플릿 2개가 통과하면 위 세 벡터와 직교하는 Walsh 패턴 30개를 양사에 15개씩 추가해서 같은 흐름을 실행해줘.

README에 OpenFHE 버전, CKKS 설정, 빌드·실행 명령을 적어줘.
최종 응답에는 변경 파일, 실제로 실행한 명령, 2개·32개 설정의 평문/CKKS 점수와 판정,
최대 절대 오차를 남겨줘. 가능하면 암호문 매칭과 공동 복호화 시간을 따로 기록해줘.
실행하지 못한 항목과 측정하지 못한 수치는 이유를 적어줘.
