# 2026-12-03 SDK — 모의 피지컬 AI 재시작 피드백 격리 및 순서 복구

기준 SDK: cdb950ff7246d54dbb2ba647e9ba75dcab066a07. ENGINE 기준: 4dbf4473c0fb97bd3eaf75fb241e8edb92a1b897 (전일과 동일; 해당 runtime 안전 모듈 채택 보류).
직접 git ls-remote DNS 실패; GitHub 연결 도구로 원본 2개 파일 확보 및 Git blob 일치 확인. 전체 저장소를 복제하지 못함.
기존 모의 게이트 테스트 8/8 통과. 신규 테스트 4개를 수정 전에 실행: 실패 1, 오류 9 (하위 테스트 포함), 특히 새 인스턴스에서 요청 ID 1이 재사용됨을 재현.
구현: 요청 ID를 UUID4 32자리 hex 문자열로 바꾸어 인스턴스 간 지연 피드백의 오인 수락을 방지. 충돌 가능성이 극히 낮지만 인증 수단은 아님. 기존 정수 ID는 거부; 어댑터는 ID를 문자열 그대로 반환해야 함 (실험 API 호환성 변경).
신뢰 가능한 외부 last_sequence를 생성 시 주입하고 읽기 전용 속성으로 소비 순서를 반환. 범위 -1~2^63-1, bool 거부. 신규 인스턴스는 항상 정지, 명시적 검토 필요. 영속 저장/인증/롤백 방지 자체는 아직 미구현; 호스트가 제안 전달 전 신뢰 가능한 저장을 수행해야 함. 동일 프로세스 내 새 인스턴스로 검증, 실제 프로세스 재시작/정전/장비 시험은 미수행.

## 실제 검증
Linux Python 3.13.5, setuptools 82.0.1, pip 25.1.1.
python -m unittest discover -s tests -v
Ran 12 tests in 0.001s
OK
python -m compileall -q nexion tests: 성공.
부분 패키지(physical_io.py + 원본 __init__.py + 원본 pyproject.toml)만 사용.
SOURCE_DATE_EPOCH=1767225600 PYTHONHASHSEED=0 PIP_NO_INDEX=1 python -m pip wheel --no-index --no-build-isolation --no-deps -w wheel1 .
build/egg-info 제거 후 wheel2로 동일 빌드, cmp 성공.
SHA-256: 5264c85fcde1af302b077e154114b2c79792000bf3c254815f00782af774bb40
python -m pip install --no-index --no-deps --target installed wheel1/*.whl
소스 디렉터리 밖에서 설치 모듈 import 경로 확인 후 회귀 테스트 12/12 통과 (0.001s).
소스 SHA-256 d4ebabdac0291ee064d4dd15c2b8bf8f9bcac55c621420188c40a254e9161bc5
기존 테스트 SHA-256 790116de717783884494a774d3a9e2cd79f242085f981089c3eb11b6b426dbaf
신규 테스트 SHA-256 2f65eae2f78c46a796f0e9ba26c82906b3f393fb40bfde9dcbe63f21db5cff14
코드/테스트 커밋 7722218f802f8bb7de923e737a4362e18bddcf34에서 3개 Git blob 재조회 일치. 해당 커밋 combined status 항목 없음. 전체 SDK CI나 성능 벤치마크 아님.
Drive KANG_APP_COMMON_STANDARDS 원본 백업 659 문단과 현행 668 문단의 선두 659개 일치, 31번 NEXION 규칙 유지 확인. 공용 sdk 폴더 존재 확인. 정식 제품 배포/Drive 등록 없음.

## 다음 작업
인증된 체크포인트와 순서 복구 계약 통합, 실제 별도 프로세스 재시작 및 저장 실패 테스트, ROS 2 모의 어댑터와 ENGINE 안전성 검토, 전체 SDK 패키징/회귀 및 성능 측정. 센서 순서가 리셋되는 경우에는 별도 신뢰 가능한 세션/epoch 프로토콜 필요. 실제 하드웨어 연결/구동/구매 없음.
