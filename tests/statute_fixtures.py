"""국가법령정보센터 PDF에서 뽑은 텍스트를 흉내 낸 쪽 목록. 실제 PDF에서 확인한 패턴을 담았다."""

EN_PAGES = [
    # 1쪽: 표지
    "법령, 판례 등 모든 법령정보를 한 번에 검색 OK !\n"
    "LABOR STANDARDS ACT\n"
    "[Enforcement Date 20. Aug, 2026.] [Act No.21373, 19. Feb, 2026., Amendment by\n"
    "Other Act]\n"
    "고용노동부 (근로기준정책과 - 해고, 취업규칙, 기타)044-202-7534\n"
    "법제처 국가법령정보센터\nwww.law.go.kr\n2026.11.26",
    # 2쪽: 머리글 블록 + 본문
    "「LABOR STANDARDS ACT」\n"
    "LABOR STANDARDS ACT\n"
    "[Enforcement Date 20. Aug, 2026.] [Act No.21373, 19. Feb, 2026., Amendment by Other Act]\n"
    "고용노동부 (근로기준정책과 - 해고, 취업규칙, 기타) 044-202-7534\n"
    "CHAPTER I GENERAL PROVISIONS\n"
    "Article 1 (Purpose) The purpose of this Act is to establish the standards of working\n"
    "conditions.\n"
    "Article 7-2 (Composition and Operation of the Committee for Review of Information on\n"
    "Overdue Wages) (1) The committee shall be composed of part-\n"
    "time members.\n"
    "법제처 1 국가법령정보센",
    # 3쪽: 바닥글이 두 줄로 갈라진 다음 쪽, 본문 속 인용, 삭제 조문, 시행일 안내
    "터\n"
    "「LABOR STANDARDS ACT」\n"
    "CHAPTER IV WORK HOURS AND RECESS\n"
    "Article 55 (Holidays) (1) An employer shall guarantee to employees at least one paid holiday per week\n"
    "on the average. <Amended on Mar. 20, 2018>\n"
    "(2) An employer shall guarantee paid holidays as prescribed by Presidential Decree, subject to\n"
    "Article 20 (1) of the Act on Holidays.<Added on Mar. 20, 2018>\n"
    "[Enforcement Date] The amended provisions of Article 55(2) shall enter into force on the following dates:\n"
    "1. A business regularly employing at least 300 employees: January 1, 2020;\n"
    "Article 56 Deleted. <Jan. 15, 2019>\n"
    "CHAPTER VI-2 PROHIBITION AGAINST WORKPLACE HARASSMENT\n"
    "Article 76-2 (Prohibition against Workplace Harassment) No employer shall cause harm.\n"
    "[This Article Newly Inserted on Jan. 15, 2019]\n"
    "법제처 2 국가법령정보센터",
]

KO_PAGES = [
    "근로기준법\n근로기준법\n"
    "[시행 2026. 10. 8.] [법률 제21533호, 2026. 4. 7., 일부개정]\n"
    "고용노동부 (근로기준정책과 - 해고, 취업규칙, 기타) 044-202-7534\n"
    "제1장 총칙\n"
    "제1조(목적) 이 법은 근로조건의 기준을 정함을 목적으로 한다.\n"
    "제7조의2(위원회) ① 위원회를 둔다. <신설 2012. 2. 1.>\n"
    "제4장 근로시간과 휴식\n"
    "제54조(휴게) ① 사용자는 근로시간이 4시간인 경우에는 30분 이상의 휴게시간을 근로\n"
    "시간 도중에 주어야 한다.\n"
    "② 휴게시간은 근로자가 자유롭게 이용할 수 있다.\n"
    "제54조(휴게) ① 사용자는 근로시간이 4시간인 경우에는 30분 이상의 휴게시간을 주어야 한다. 다만, 근로자가\n"
    "요청한 때에는 그러하지 아니하다. <개정 2026. 6. 9.>\n"
    "② 휴게시간은 근로자가 자유롭게 이용할 수 있다.\n"
    "[시행일: 2026. 12. 10.] 제54조\n"
    "법제처 1 국가법령정보센터",
    "근로기준법\n"
    "제55조(휴일) ① 사용자는 근로자에게 1주에 평균 1회 이상의 유급휴일을 보장하여야 한다. <개정 2018. 3. 20.>\n"
    "제56조 삭제 <2019. 1. 15.>\n"
    "제60조(연차 유급휴가) ① 사용자는 15일의 유급휴가를 주어야 한다. <개정 2026. 9. 1.>\n"
    "제44조의4(임금비용) ① 도급인은 임금비용을 구분하여 지급하여야 한다.\n"
    "[시행일: 2027. 1. 1.] 제44조의4\n"
    "제116조(과태료) ① 과태료를 부과한다. <신설 2021. 4. 13.>\n"
    "1. 직장 내 괴롭힘을 한 경우\n"
    "2. 임금비용을 다른 용도로 사용한 경우\n"
    "[시행일: 2027. 1. 1.] 제116조제1항제2호\n"
    "부칙 <제21533호,2026. 4. 7.>\n"
    "제1조(시행일) 이 법은 공포 후 6개월이 경과한 날부터 시행한다.\n"
    "법제처 2 국가법령정보센터",
]
