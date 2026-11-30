# fogmap

[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-green.svg)](https://mypy.readthedocs.io/)
[![CI](https://github.com/ingdya/fogmap/actions/workflows/ci.yml/badge.svg)](https://github.com/ingdya/fogmap/actions/workflows/ci.yml)

**문맥이 끊기고 연상이 도약하는 글로 바꾸는 비선형 문체 스크램블러**입니다.
짧은 글은 문장 단위로, 길고 복잡한 글은 절·구 단위로 나눠 교차 배치합니다.
원문의 사실·수치·날짜·고유명사는 유지하면서 문장 순서와 연결을 흔들어, 파편적이고 예측하기 어려운 흐름을 만듭니다.

변환과 함께 생성되는 `RestoreMap`(JSON, 선택적으로 AES-256-GCM 암호화)을 이용해
원문을 문자·공백·개행(`\n` / `\r\n` / `\r`) 단위로 완전히 복원하고 SHA-256 무결성을 검증합니다.

> **표현 범위** — Fogmap은 특정 개인이나 집단의 말투를 재현하려는 도구가 아닙니다.
> 창작을 위해 **문맥 단절·연상 도약·인과 흐름의 급격한 전환**을 조합하는 문체 변환기입니다.

---

## 목차

- [작동 방식](#작동-방식)
- [실제 변환 예시](#실제-변환-예시)
- [설치](#설치)
- [Windows 실행 파일](#windows-실행-파일)
- [CLI 사용법](#cli-사용법)
- [Python 라이브러리 사용법](#python-라이브러리-사용법)
- [연상 교란 강도](#연상-교란-강도)
- [모듈 구조](#모듈-구조)
- [성능](#성능)
- [보안 및 복원 주의사항](#보안-및-복원-주의사항)
- [한계점](#한계점)

---

## 작동 방식

```
원본 문서
    │
    ▼  [splitter.py] 무손실 분할
    │  문단 → 문장 → 절/구 단위 슬라이싱
    │  숫자·날짜·URL·이메일·약어·괄호 내부 보호
    │
    ▼  [scrambler.py] 비선형 재구성
    │  ① 다중 초안 탐색 + 국소 최적화 (swap·구간 역전으로 순서 후보 확장)
    │  ② 연상 에코를 남기는 주제 점프 (희귀 어휘의 약한 연결 + 문맥 단절)
    │  ③ 인과·시간 순서 교란 (원거리 편향, 역순·비선형 배치)
    │  ④ 논리 접속어 약화 (따라서/결론적으로/However 등 제거)
    │  ⑤ 감각·일상 단편 삽입 및 문장 간격 변주
    │  ⑥ 미완성 절 연결 (콤마·접속 어미 다음에 다른 맥락을 이어 배치)
    │
    ├──▶ 스크램블 텍스트 (scrambled.txt)  ← 메타데이터·마커 없음
    │
    └──▶ [crypto.py] RestoreMap 직렬화
         원본 조각 ID/text/order/offset + 노이즈 추적
         SHA-256 무결성 해시 기록
         선택: AES-256-GCM 암호화 (Scrypt 키 파생)
              ▼
         restore.map.json (or .enc.json)

복원
    RestoreMap ──▶ [decoder.py]
    scrambled_sha256 검증 → 노이즈 제거 → 순서 재조립
    original_sha256 검증 → 원본 100% 복원
```

---

## 실제 변환 예시

### 원문

```
1. 분기 실적 요약
2026년 11월 25일 기준 신규 결제 시스템의 월간 처리량은 1,250,000건에 도달했다.
따라서 서버 평균 응답 지연 시간은 42.5ms 이하로 유지되어야 한다.

2. 장애 원인 분석
하지만 2026-11-20 오후 14:30경 데이터베이스 커넥션 풀이 고갈되었으며,
이로 인해 API Gateway에서 503 오류가 312회 발생했다.

3. 향후 조치 계획
먼저 읽기 전용 복제본을 2대 증설하고, 다음으로 비용 상한을 4,500,000원으로 제한한다.
```

### 변환 후 (`--level 2`)

```
2026-11-20 오후 14:30경 데이터베이스 커넥션 풀이 고갈되었으며, 2026년 11월 25일 기준
신규 결제 시스템의 월간 처리량은 1,250,000건에 도달했다. 창유리가 버스 진동에 맞춰
한 번씩 가늘게 떨렸다. 읽기 전용 복제본을 2대 증설하고, 라벨이 반쯤 떨어진 병이
선반 맨 뒤에 서 있었다.
API Gateway에서 503 오류가 312회 발생했다.
서버 평균 응답 지연 시간은 42.5ms 이하로 유지되어야 한다. — 그 이야기가 아니라
비용 상한을 4,500,000원으로 제한한다.

화이트보드 마커 뚜껑이 테이블 모서리에서 굴러 바닥에 떨어졌다.

3. 향후 조치 계획

냉장고 압축기 소리가 멈추고 나니 방이 더 조용해졌다. 2. 장애 원인 분석
달력 귀퉁이가 조금 찢어진 채로 계속 그 자리에 있다. 1. 분기 실적 요약
```

> 핵심 수치 `1,250,000건`, `42.5ms`, `2026-11-20`, `14:30`, `503`, `312회`, `4,500,000원`은
> 모두 원형 그대로 유지됩니다.

### 복원 후

원본과 **글자·공백·개행 100% 일치**.

---

## 설치

Python **3.11 이상**이 필요합니다.

```bash
# 저장소 클론
git clone https://github.com/ingdya/fogmap.git
cd fogmap

# 가상환경 생성 및 활성화
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

# 패키지 설치
pip install -e .

# 개발·테스트 도구 포함 설치 (pytest, mypy)
pip install -e ".[dev]"
```

`uv`를 사용하는 경우:

```bash
uv pip install -e ".[dev]"
```

설치 후 `fogmap` CLI 또는 `python -m fogmap` 으로 실행합니다.

---

## Windows 실행 파일

[GitHub Releases](https://github.com/ingdya/fogmap/releases)에서 GUI와 CLI 실행 파일을 내려받을 수 있습니다.

- **Fogmap-Playground-GUI.exe** — 원문과 변환문을 나란히 보고, 강도와 Seed를 바꿔 결과를 비교합니다. 원문 복원 후 변환문 또는 복원문을 UTF-8 텍스트로 저장할 수 있습니다.
- **Fogmap-Playground-CLI.exe** — 설치 없이 기존 `encode`, `decode`, `verify` 명령을 실행합니다.

다음 버전을 릴리스할 때는 `pyproject.toml`의 버전을 올리고 같은 버전의 `v` 태그를 푸시합니다. GitHub Actions가 Windows용 두 실행 파일을 빌드해 Release에 첨부합니다. 예: `v0.2.0`.

```powershell
.\Fogmap-Playground-CLI.exe encode .\report.txt --out .\scrambled.txt --map-out .\restore.map.json --level 2
.\Fogmap-Playground-CLI.exe decode .\scrambled.txt --map .\restore.map.json --out .\restored.txt
```

---

## CLI 사용법

### encode — 문서 변환

```bash
fogmap encode report.txt \
  --out scrambled.txt \
  --map-out restore.map.json \
  --level 2 \
  --seed 20261125
```

| 옵션 | 설명 |
|---|---|
| `input_path` | 변환할 UTF-8 원본 파일 경로 |
| `--out` | 스크램블된 출력 파일 경로 |
| `--map-out` | RestoreMap 출력 경로 |
| `--level 1\|2\|3` | 연상 교란 강도 (기본값: `2`) |
| `--seed INT` | 재현 가능한 정수 시드 (미지정 시 보안 랜덤 생성) |
| `--encrypt-key-file PATH` | RestoreMap 암호화용 키 파일 경로 |
| `--key TEXT` | RestoreMap 암호화용 인라인 키 |

RestoreMap 암호화 사용 예시:

```bash
# 키 파일 사용
echo "my-secret-passphrase" > secret.key
fogmap encode report.txt \
  --out scrambled.txt \
  --map-out restore.enc.json \
  --level 3 \
  --encrypt-key-file secret.key

# 인라인 키 사용
fogmap encode report.txt \
  --out scrambled.txt \
  --map-out restore.enc.json \
  --key "my-secret-passphrase"
```

### decode — 원본 복원

```bash
# 평문 RestoreMap
fogmap decode scrambled.txt \
  --map restore.map.json \
  --out restored.txt

# 암호화된 RestoreMap
fogmap decode scrambled.txt \
  --map restore.enc.json \
  --out restored.txt \
  --key-file secret.key
```

### verify — 무결성 검증

복원된 파일이 RestoreMap에 기록된 원본 SHA-256 해시와 일치하는지 확인합니다.

```bash
fogmap verify restored.txt --map restore.map.json

# 암호화된 맵
fogmap verify restored.txt --map restore.enc.json --key-file secret.key
```

검증 성공 시 `exit code 0`, 실패 또는 오류 시 `exit code 1`을 반환합니다.

---

## Python 라이브러리 사용법

```python
from fogmap import (
    scramble_document,
    decode_document,
    verify_document,
    encrypt_restore_map,
    decrypt_restore_map,
    serialize_restore_map,
    deserialize_restore_map,
)

original = (
    "2026년 11월 25일 기준 서버 가용성은 99.95%이며, 월 비용은 $2,400입니다.\n"
    "따라서 백업 노드는 최소 2개로 유지해야 합니다.\n\n"
    "하지만 피크 시간대 트래픽이 150% 증가하면 자동 확장이 필요합니다."
)

# 1. 변환 (seed 고정 시 항상 동일한 결과)
result = scramble_document(original, level=2, seed=42)
print(result.scrambled_text)

# 2. RestoreMap 암호화 저장
encrypted_map = serialize_restore_map(result.restore_map, key="my-passphrase")
with open("restore.enc.json", "w", encoding="utf-8") as f:
    f.write(encrypted_map)

# 3. 복원
with open("restore.enc.json", encoding="utf-8") as f:
    loaded_map = deserialize_restore_map(f.read(), key="my-passphrase")

restored = decode_document(result.scrambled_text, loaded_map)
assert restored == original  # 100% 일치

# 4. 무결성 검증
report = verify_document(restored, loaded_map)
print(f"valid={report.valid}, sha256={report.actual_sha256[:16]}...")
```

### 커스텀 예외 처리

```python
from fogmap import (
    DecryptionError,
    InvalidRestoreMapError,
    RestoreIntegrityError,
)

try:
    loaded_map = deserialize_restore_map(map_payload, key="wrong-key")
except DecryptionError as e:
    print(f"키 오류 또는 맵 변조: {e}")

try:
    restored = decode_document(tampered_text, restore_map)
except RestoreIntegrityError as e:
    print(f"무결성 검증 실패: {e}")

try:
    bad_map = RestoreMap.from_json('{"invalid": true}')
except InvalidRestoreMapError as e:
    print(f"맵 스키마 오류: {e}")
```

---

## 연상 교란 강도

| Level | 명칭 | 분할 단위 | 주요 동작 |
|:---:|---|---|---|
| **1** | 문맥 교란 | 문장 | 문단 간 문장 재배치 · 접속어 약화 · 저빈도 감각 단편 삽입 |
| **2** *(기본)* | 단편 교차 | 절/구 | 복문 절 분할 · 주제 간 인터리빙 · 콤마 절 강제 연결 · 중빈도 단편 |
| **3** | 고밀도 와해 | 세분화 구 | 최대 2단계 재귀 구 분할 · 강한 역순·비선형 편향 · 고빈도 단편 삽입 |

**팩트 보호 범위** — 어느 레벨에서도 아래 토큰은 중간에 쪼개지지 않습니다:

- 숫자·소수·백분율·통화 (`1,250,000건`, `42.5ms`, `₩4,500,000`, `18.4%`)
- 날짜·시간 (`2026년 11월 25일`, `2026-11-20`, `14:30`)
- URL·이메일 (`https://api.example.com/v2/...`, `ops@example.com`)
- 버전·약어 (`v2.4.1`, `Dr.`, `e.g.`, `API`, `CTO`)
- 괄호·인용부호 내부 (`(최대 3회)`, `"확정 수치"`)

---

## 모듈 구조

```
src/fogmap/
├── __init__.py      # 공개 API 내보내기
├── __main__.py      # python -m fogmap 엔트리포인트
├── models.py        # Chunk, MapNode, RestoreMap, 예외 계층 (frozen dataclass)
├── splitter.py      # 100% 무손실 문단/문장/절/구 분할 · 팩트 토큰 보호
├── scrambler.py     # 연상 에코 · 다중 초안/모의 담금질 · 접속 약화 · 단편 삽입
│                    #   └─ 작은 문서: 전체 후보 점수화, 큰 문서: 토픽 버킷 샘플링
│                    #   └─ 전 구간: 제한된 swap/구간 역전 탐색
├── decoder.py       # 노이즈 제거 · 순서 재조립 · 오프셋/SHA-256 무결성 검증
├── crypto.py        # JSON 직렬화 · Scrypt + AES-256-GCM 암호화/복호화
└── cli.py           # encode / decode / verify CLI 파서 · UTF-8 바이트 I/O

tests/
├── test_roundtrip_and_splitter.py   # 100% 무손실 왕복 테스트 (다양한 문서 유형)
├── test_scrambler.py                # 레벨별 구조 변화 · 시드 재현성 · 대용량 품질
├── test_crypto_and_integrity.py     # 암호화/복호화 · 스키마 검증 · 변조 예외
└── test_cli.py                      # CLI 서브커맨드 · 비정상 입력 exit code
```

---

## 성능

**측정 환경**: Python 3.11.9, Windows 11, AMD CPU (단일 스레드)

| 문서 크기 | 비유 | Level 1 | Level 2 | Level 3 |
|---|---|---:|---:|---:|
| ~5,000자 | A4 2–3장 | < 0.01s | < 0.01s | 0.01s |
| ~20,000자 | 에세이 | 0.03s | 0.09s | 0.15s |
| ~50,000자 | 단편소설 | 0.14s | 0.52s | 0.92s |
| ~100,000자 | 중편소설 | 0.52s | 2.19s | 4.01s |
| **~250,000자** | **장편소설 1권** | **0.16s** | **0.31s** | **0.44s** |

> 64조각 초과 시 토픽 버킷 O(N) 최적화가 활성화됩니다.  
> 소설 1권 기준 암호화(`encrypt`)·복호화(`decrypt`)·복원(`decode`)은 추가 **0.1~0.2초** 이내.

**RestoreMap 파일 크기** (소설 1권, 250,000자 기준)

| Level | 평문 맵 | 암호화 맵 |
|---|---:|---:|
| 1 | ~2.5 MB | ~3.3 MB |
| 2 | ~4.8 MB | ~6.0 MB |
| 3 | ~7.5 MB | ~9.2 MB |

---

## 보안 및 복원 주의사항

### RestoreMap 보관

스크램블된 출력 파일(`scrambled.txt`)에는 메타데이터·마커가 전혀 포함되지 않는 대신,
`RestoreMap`에 원본 조각의 **원문(`text`)과 오프셋**이 기록됩니다.

```
⚠️  기밀 문서를 다룰 때는 반드시 --encrypt-key-file 또는 --key 로
    RestoreMap을 암호화하고, 키를 스크램블 파일과 분리 보관하세요.
```

| 항목 | 위험 시나리오 | 대응 |
|---|---|---|
| RestoreMap 평문 유출 | 원본 내용 복원 가능 | 항상 암호화 |
| 키 분실 | 암호화된 맵 영구 복구 불가 | 키 별도 백업 |
| 맵 또는 scrambled 파일 변조 | `RestoreIntegrityError` 발생 후 복원 중단 | 무결성 자동 검증 |
| 편집기로 파일 재저장 | 개행 변환(`\r\n`→`\n`)으로 SHA-256 불일치 | 반드시 바이너리/UTF-8 모드 유지 |

### 암호화 스펙

| 항목 | 사양 |
|---|---|
| 키 파생 | Scrypt (N=16384, r=8, p=1) |
| 암호화 | AES-256-GCM (nonce 12 byte, salt 16 byte) |
| 인증 태그 | 128 bit (변조 감지) |
| 출력 형식 | JSON envelope (`fogmap-encrypted-map`) |

---

## 한계점

- **분할 휴리스틱 의존성**  
  문장·절 경계는 정규표현식 기반입니다. 비정형 특수 약어나 도메인 고유 표기가 정규표현식 보호 목록에 없으면 경계가 예상과 다르게 나뉠 수 있습니다. 무손실 복원 불변식 자체는 영향을 받지 않습니다.

- **단일 문단 문서의 주제 점프 약화**  
  문단이 하나뿐인 짧은 문서는 주제 버킷이 인위적으로 분할되므로, 실제 여러 문단을 가진 문서 대비 주제 점프 효과가 약할 수 있습니다.

- **노이즈 풀 고정 (한국어 40개, 영어 40개)**  
  문서가 충분히 길면 같은 감각 단편이 반복 등장할 수 있습니다. 커스텀 단편 주입 기능은 현재 미지원입니다.

- **개행 보존 엄격성**  
  복원은 `\r\n`과 `\n`을 구별합니다. 편집기나 git에서 개행을 자동 변환하면 SHA-256 검증이 실패합니다. `.gitattributes`에 `* -text` 또는 `*.txt eol=crlf` 설정을 권장합니다.

- **병렬화 미지원**  
  현재 단일 스레드 순차 처리입니다. 초대형 문서(100만자 이상) 처리에는 멀티프로세싱 확장이 필요합니다.

---

## 테스트 실행

```bash
pytest -v
```

| 테스트 파일 | 검증 항목 |
|---|---|
| `test_roundtrip_and_splitter.py` | 빈 문자열·CRLF·이모지·숫자 포함 등 다양한 문서 왕복 100% 일치 |
| `test_scrambler.py` | 레벨별 세분화·시드 재현성·대용량 버킷 품질·잘못된 옵션 예외 |
| `test_crypto_and_integrity.py` | 암호화 왕복·키 오류·변조 감지·스키마 검증 |
| `test_cli.py` | encode/decode/verify 서브커맨드·비정상 입력 exit code |

---

## 라이선스

MIT License — 자세한 내용은 [LICENSE](LICENSE) 파일을 참조하세요.
