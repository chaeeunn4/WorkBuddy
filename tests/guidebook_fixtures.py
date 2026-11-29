"""금융 가이드북 PDF를 글꼴로 나눈 결과(쪽별 영어·한국어 텍스트)를 흉내 낸 것.
실제 PDF에서 확인한 패턴: 목차 머리글은 왼쪽 쪽에만, 장 도입 만화, 한 쪽에 여러 소절,
사례 박스, 요약, 세로 장 표시, 장식 첫 글자, 원문 오타 '2)', 연락처 표, 부록 표,
부록을 가리키는 본문, 큰 글자 제목 줄, 그림."""

from preprocess.guidebook.layout import PageText

TOPICS = {"chapters": {"1": "banking", "2": "fraud"}, "sections": {"2-1": "voice_phishing"}}

REFS = {
    "references": {
        "1": {"title": "Bank Branches Offering Services", "pages": [12, 12], "include": False,
              "reason": "낡기 쉬운 지점 목록", "note_en": "Ask your bank about a foreigner desk."},
        "2": {"title": "Bank Phone Numbers for Customer Services in Foreign Languages", "pages": [13, 13],
              "include": True, "topic": "banking", "status": "unverified",
              "columns": "Name of Bank | Phone No. | Languages Available",
              "entities": {"Woori Bank": ["Woori Bank"], "Hana Bank": ["Hana Bank"],
                           "Standard Chartered Bank": ["Standard"]},
              "drop_lines": ["Chartered Bank"]},
    },
    "extra_links": [{"pattern": "below phone number of the bank", "ref": "2"}],
}

# (쪽, 제목 줄, 모양) — 실제로는 글자 크기·굵기로 layout.extract가 뽑는다
HEADINGS = {
    5: [("1. Using Banking Services", "h13"), ("(1) Opening a Bank Account", "h13"),
        ("1. 은행 이용하기", "h12"), ("(1) 통장 만들기", "h12")],
    6: [("(2) U sing an ATM and", "h13"), ("Transferring Money", "h13"),
        ("(3) Using Internet Banking", "h13"),
        ("(2) ATM 이용하기", "h12"), ("3) 인터넷뱅킹 이용하기", "h12"), ("① ① 사이트 확인", "b")],
}
FIGURES = {5: (1, 0.2), 7: (2, 0.5)}     # 쪽: (그림 수, 면적 비율)


def pages() -> list[PageText]:
    p = {}
    p[1] = ("FINANCIAL\nGUIDE BOOK", "외국인을 위한 금융생활 가이드북")
    p[2] = ("Table of Contents\n"
            "How to Use Banking Services 4\n"
            "1. Using Banking Services 5\n"
            "(1) Opening a Bank Account 5\n"
            "(2) Using an ATM and Transferring Money 6\n"
            "(3) Using Internet Banking 6",
            "목 차\n은행 이용하기")
    p[3] = ("How to Prevent Financial Fraud 8\n"
            "1. Voice Phishing and Some Common 9\n"
            "Characteristics\n"
            "(1) What is Voice Phishing? 10\n"
            "References 12\n"
            "1. Bank Branches Offering Services for Foreign 12\n"
            "Residents",
            "금융사기 예방하기")
    p[4] = ("Let's talk about banks!", "은행에 대해 이야기해 볼까요?")
    p[5] = ("1. Using Banking Services\n"
            "(1) Opening a Bank Account\n"
            "Bring your passport and alien registration card. You can apply for a cash with-\n"
            "drawal card.\n"
            "I.\nHow\nto\nUse\nBanking",
            "1. 은행 이용하기\n(1) 통장 만들기\n여권과 외국인등록증을 가지고 은행에 가서 통장을 만듭니\n다.\nⅠ.\n은행\n이용하기")
    p[5] = (p[5][0].replace("drawal card.", "drawal card. (Please see 'Reference 2' (p.13))\n"
                            "Source: Woori Bank (wooribank.com)"),
            p[5][1].replace("다.\n", "다(p.13 '참고 자료 2' 참조).\n", 1))
    p[6] = ("(2) U sing an ATM and\nTransferring Money\n"
            "I f you use an ATM, check the fee. I am sure it is easy.\n"
            "(3) Using Internet Banking\n"
            "S cammers may copy bank websites.",
            "(2) ATM 이용하기\nATM을 이용할 때는 수수료를 확인합니다.\n"
            "3) 인터넷뱅킹 이용하기\n사기범이 은행 사이트를 흉내 낼 수 있습니다.\n"
            "① ① 사이트 확인\n주소를 확\n인합니다.")
    p[7] = ("Wrap-up\n1. It is convenient to use a bank. See 'Reference 1' (p.12) for branches.",
            "정리하기\n1. 은행을 이용하면 편리합니다.")
    p[8] = ("How to Prevent Financial Fraud", "금융사기 예방하기")
    p[9] = ("Hello, I got a strange call.", "이상한 전화를 받았어요.")
    p[10] = ("Financial Wisdom to Learn from Actual Cases\nMr. K sent money to a scammer.\n"
             "(1) What is Voice Phishing?\nScammers pretend to be the police. "
             "Refer to the below phone number of the bank.",
             "사례로 배우는 금융지혜\nK씨는 사기범에게 돈을 보냈습니다.\n"
             "(1) 보이스 피싱이란?\n사기범은 경찰을 사칭합니다.")
    p[11] = ("Bank call centers", "은행 1588-1111 02-123-4567 1599-1111 1577-2222 1588-3333 1544-4444")
    p[12] = ("References\n1. Bank Branches Offering Services\nWoori Bank Ansan 031-111-1111",
             "부록\n외국인 전용 창구")
    p[13] = ("2. Bank Phone Numbers for Customer Services in Foreign Languages\n"
             "Name of Bank Phone No. Languages Available\n"
             "Woori Bank 1599-2288 English, Chinese,\nVietnamese\n"
             "Hana Bank 1599-6111 English\n(Call-center)\n1599-1111 Nepali\n"
             "Standard 1577-7744 English\nChartered Bank\n"
             "VII.\nReferences",
             "은행별 외국어 상담 콜센터 전화번호\n우리은행 영어, 중국어")
    p[14] = ("", "")
    return [PageText(n, en, ko, tuple(HEADINGS.get(n, ())), *FIGURES.get(n, (0, 0.0)))
            for n, (en, ko) in sorted(p.items())]
