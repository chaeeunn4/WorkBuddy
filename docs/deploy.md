# 배포 (버셀 + Hugging Face 비공개 Dataset)

```
폰/PC ──https──▶ 버셀 (api/index.py → FastAPI: 화면 + API)
                  ├─ 코드: GitHub 저장소 (가이드북 데이터 없음 → 공개돼도 안전)
                  ├─ 비밀 값: 버셀 환경변수 (API 키, HF 토큰, 접속 코드)
                  └─ 검색 데이터: 첫 요청 때 HF 비공개 Dataset에서 받아 /tmp/wb-data에 풂
```

- 무료: 버셀 Hobby(개인·비상업). 함수 메모리 2GB, 요청당 최대 60초로 설정(`vercel.json`), Python 함수 크기 한도 500MB (의존성 약 380MB)
- 잠들었다 깨면 첫 요청이 몇 초 느림 (데이터 받기 + 색인 열기)
- 보호: 접속 코드(`ACCESS_CODE`), IP별 요청 수 제한(`RATE_PER_MINUTE`, `RATE_PER_DAY`). 공개 배포에서는 `/api/docs`를 숨김

## 1. 데이터 묶음 만들기 (내 PC)

```powershell
python -m app.deploy pack            # .env의 EMBED_MODEL 인덱스로 dist/workbuddy-data.zip 생성
```
출력의 `sha256`을 적어 둡니다. `dist/`는 커밋하지 않습니다 (`.gitignore`).

## 2. Hugging Face 비공개 Dataset

1. huggingface.co → New → **Dataset** → 이름 `workbuddy-data` → **Private** → Create
2. Files → Add file → Upload files → `dist/workbuddy-data.zip` → Commit
3. Settings → Access Tokens → Create new token → **Fine-grained** → 이 Dataset에 **read** 권한만 → 토큰 복사

## 3. 버셀

1. vercel.com → GitHub로 로그인 → Add New → Project → `chaeeunn4/WorkBuddy` Import
2. Framework Preset: **Other** (빌드 명령 없음)
3. Environment Variables:

| 이름 | 값 |
| --- | --- |
| `API_KEY` | 게이트웨이 키 (.env와 같음) |
| `EMBED_MODEL` | .env와 같은 값 (묶음을 만든 모델) |
| `WORKBUDDY_DATA_DIR` | `/tmp/wb-data` |
| `WORKBUDDY_DATA_REPO` | `<HF 아이디>/workbuddy-data` |
| `HF_TOKEN` | 2-3의 토큰 |
| `WORKBUDDY_DATA_SHA256` | 1의 sha256 |
| `ACCESS_CODE` | 접속 코드 (공유할 사람에게만 알려 줌) |
| `RATE_PER_MINUTE` / `RATE_PER_DAY` | `10` / `150` |

.env에 `BASE_URL`, `ROUTER_MODEL`, `ANSWER_MODEL`, `EXTRACT_MODEL`, `ROUTER_TAU` 등을 따로 적어 썼다면 같은 값을 넣습니다 (없으면 코드 기본값).

4. Deploy → `https://<프로젝트>.vercel.app/api/health` 가 `{"ok": true, "access_required": true}` 이면 성공
5. Settings → Git → Production Branch: `main` (dev → main을 merge하면 실제 주소에 반영. 다른 브랜치는 미리보기 주소로 배포됨)

## 데이터 바꿨을 때

`pack` → HF에 같은 이름으로 다시 올림 → 버셀 `WORKBUDDY_DATA_SHA256` 수정 → Redeploy

## 과제 제출로 저장소를 공개할 때

- 저장소에는 가이드북 데이터, 검색 색인, `.env`가 없습니다 (Git 기록 포함). 확인:
  ```powershell
  git log --all --oneline -- data/processed data/index data/raw _pdfs .env data/eval/answer_contexts.jsonl
  ```
  아무것도 안 나오면 안전합니다.
- 공개 중에는 접속 코드를 바꿔 두면 좋습니다 (버셀 환경변수 수정 → Redeploy).

## 문제가 생기면

| 증상 | 확인 |
| --- | --- |
| 함수 크기 초과 (500MB) | 버셀 환경변수 `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` → Redeploy |
| 첫 요청 503 | 버셀 Logs: "데이터 묶음을 받지 못했습니다" → `WORKBUDDY_DATA_REPO`, `HF_TOKEN` / "sha256이 다릅니다" → 값 다시 확인 |
| 인덱스가 없습니다 | `EMBED_MODEL`이 묶음을 만든 모델과 다름 |
| ChromaDB·sqlite 오류 | 버셀 실행 환경과 호환 문제. Logs 내용을 확인 (대안: Render) |

로그에는 사용자 메시지와 값이 남지 않습니다 (경로와 오류 종류만).
