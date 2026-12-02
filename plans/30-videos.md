# 30편 기획안 — 무대사 알고리즘 시각화 채널

## 이 기획의 전제

2026년 11월 수익 정지 물결에서 TeamYouTube가 가장 많이 인용한 사유는
"획일적·반복 콘텐츠"였습니다(11월 20~24일 공개 답변 33회). 판정은 영상 단위가
아니라 **채널 단위**입니다. 따라서 이 기획의 설계 원칙은 하나입니다:

> **매 편이 서로 다른 질문에 답한다.** 같은 템플릿에 입력만 바꾼 영상은
> 몇 편이든 "한 편"으로 취급될 수 있다.

그래서 30편은 알고리즘 조합만 바꾸는 게 아니라 **질문의 종류 자체를**
6개 축으로 돌립니다: 속도 비교 / 입력 모양의 영향 / 최악 케이스 / 작동 원리
해부 / 상식 뒤집기 / 소리.

---

## 축 1. 정면 비교 (6편)

가장 직관적인 훅. 쇼츠용.

| # | 질문 | 명령 |
|---|---|---|
| 1 | 느린 3대장 중 누가 제일 느린가 | `--preset shorts --mode race --algos bubble,insertion,selection --title "THE SLOW THREE"` |
| 2 | 빠른 3대장의 실제 격차는 | `--preset shorts --mode race --algos quick,merge,heap --title "THE FAST THREE"` |
| 3 | O(n²)와 O(n log n)의 체감 차이 | `--preset shorts --mode race --algos bubble,heap,quick` |
| 4 | Shell Sort는 어느 쪽에 가까운가 | `--preset shorts --mode race --algos insertion,shell,quick --title "WHERE DOES SHELL SIT?"` |
| 5 | 교환 횟수만 보면 순위가 바뀐다 | `--preset shorts --mode race --algos selection,bubble,cocktail --title "FEWEST SWAPS WINS?"` |
| 6 | 9개 전부, 같은 예산 (롱폼 1호) | `--preset wide --mode rounds --algos bubble,cocktail,gnome,insertion,selection,shell,heap,merge,quick --seconds 70` |

## 축 2. 입력의 모양이 바꾸는 것 (6편)

같은 알고리즘, 다른 데이터. 결과가 뒤집히는 게 훅.

| # | 질문 | 명령 |
|---|---|---|
| 7 | 이미 정렬된 배열에선 누가 이기나 | `--shape nearly --mode race --algos bubble,insertion,quick` |
| 8 | 완전히 거꾸로면 어떻게 되나 | `--shape reverse --mode race --algos bubble,insertion,heap` |
| 9 | 중복값이 많으면 Quick이 무너진다 | `--shape fewunique --mode race --algos quick,merge,heap` |
| 10 | Insertion Sort가 Quick을 이기는 유일한 경우 | `--shape nearly --mode race --algos insertion,quick --items 64` |
| 11 | 역순 입력에서 Selection은 왜 안 느려지나 | `--shape reverse --mode race --algos selection,bubble,cocktail` |
| 12 | 네 가지 입력, 같은 알고리즘 (롱폼) | `--preset wide --seconds 80` ×4 렌더 후 편집 결합 |

## 축 3. 최악의 경우 (5편)

| # | 질문 | 비고 |
|---|---|---|
| 13 | Quick Sort를 최악으로 만드는 배열 | 이미 정렬된 입력 + 마지막 원소 피벗 |
| 14 | Bubble Sort의 최선은 얼마나 빠른가 | `--shape nearly`, 조기 종료 관찰 |
| 15 | n을 2배로 하면 실제로 몇 배 느려지나 | `--items 32` vs `--items 64` 동일 알고리즘 |
| 16 | n=16과 n=128, 같은 화면에서 | 롱폼, 그리드 |
| 17 | O(n²)가 O(n log n)을 이기는 n의 경계 | 작은 n에서 실제로 발생 |

## 축 4. 작동 원리 해부 (5편)

느린 속도로 한 알고리즘만. 교육 가치 = 광고주 친화도.

| # | 질문 | 명령 |
|---|---|---|
| 18 | Heap Sort의 힙 구축 단계가 보인다 | `--algos heap --items 32 --seconds 45` |
| 19 | Merge Sort의 병합 폭이 2배씩 커지는 모습 | `--algos merge --items 64 --seconds 45` |
| 20 | Quick Sort의 피벗이 자리를 찾는 순간 | `--algos quick --items 48 --seconds 40` |
| 21 | Shell Sort의 gap이 줄어드는 과정 | `--algos shell --items 72 --seconds 45` |
| 22 | Gnome Sort는 왜 앞뒤로 움직이나 | `--algos gnome --items 24 --seconds 35` |

## 축 5. 상식 뒤집기 (4편)

| # | 질문 |
|---|---|
| 23 | "Quick Sort가 제일 빠르다"가 틀리는 3가지 경우 |
| 24 | 비교는 적은데 더 느린 알고리즘 (Selection의 역설) |
| 25 | Bubble Sort가 실무에서 쓰이는 단 하나의 경우 |
| 26 | 교환 0번으로 정렬하기 (Merge Sort는 자리를 안 바꾼다) |

## 축 6. 소리 (4편)

이 채널만의 자산. 음정 = 값이라는 규칙이 이미 파이프라인에 있음.

| # | 질문 |
|---|---|
| 27 | 정렬되는 소리만 듣고 알고리즘 맞히기 |
| 28 | 9개 알고리즘의 소리 지문 비교 |
| 29 | 완전히 정렬된 배열의 소리 = 상행 음계 |
| 30 | 1시간 버전: 정렬 사운드 앰비언트 (시청시간 확보용) |

---

## 업로드 운영

**시청시간 산수부터.** 2027년 2월 1일 이후 신규 기준은 구독자 1,000명 +
**시청시간 8,000시간**(또는 쇼츠 2,000만 뷰)입니다. 8,000시간 = 480,000분.
평균 시청 4분짜리 롱폼이면 **누적 12만 조회**가 필요합니다.
쇼츠만으로는 거의 불가능하므로 **롱폼이 자격 획득의 본선**입니다.

| 주기 | 내용 |
|---|---|
| 주 2회 | 쇼츠 (축 1·2·5에서, 28초) |
| 주 1회 | 롱폼 8~15분 (축 3·4, 여러 렌더를 묶음) |
| 월 1회 | 장시간 앰비언트 (축 6, 시청시간 레버리지) |

쇼츠는 유입, 롱폼은 수익과 자격. 쇼츠 시청자의 롱폼 전환율은 0.5~5% 수준으로
보고되므로, 쇼츠 설명란과 고정 댓글에서 롱폼을 반드시 연결할 것.

## 업로드 전 체크리스트

- [ ] **이번 편의 질문이 지난 편과 다른가** — 가장 중요. 입력만 바꾼 건 안 됨
- [ ] 합성 콘텐츠 공개 설정: **불필요** (실존 인물·장소·사건의 사실적 합성 아님)
- [ ] 오디오는 생성된 트랙만. 외부 음원 추가 금지
- [ ] 썸네일은 이 렌더에서 추출한 프레임. 외부 이미지 금지
- [ ] 금융·의료·법률 주제로 넘어가지 않았는가 (AI 페르소나 금지 조항)

## 하지 말아야 할 것

- 하루 1편 양산 — 11월 단속의 핵심 패턴
- 같은 제목 템플릿에 숫자만 바꾸기
- 조회수를 위해 "불쾌감/충격" 쪽으로 틀기 — 단속 사유 2번
- 외부 "무료" 음원 추가 — 로열티 프리는 클레임 프리가 아님
