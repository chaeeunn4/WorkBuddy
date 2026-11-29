"""주휴수당 계산의 입력과 결과 형식."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum


class Industry(str, Enum):
    MANUFACTURING = "manufacturing"
    CONSTRUCTION = "construction"
    SERVICE = "service"
    AGRICULTURE = "agriculture"
    LIVESTOCK = "livestock"
    FORESTRY = "forestry"
    FISHERY = "fishery"
    OTHER = "other"


class Decision(str, Enum):
    CALCULATED = "calculated"      # 금액 계산 완료
    NOT_ELIGIBLE = "not_eligible"  # 요건 미충족으로 미발생
    CHECK_NEEDED = "check_needed"  # 계산하지 않고 확인 요청 + 상담 기관 안내
    ASK = "ask"                    # 입력이 빠졌거나 형식·범위가 틀려 되묻기


@dataclass(frozen=True)
class WeeklyHolidayInput:
    """입력 확인 화면(②)에서 사용자가 확정한 값.

    필수 입력 4개: hourly_wage, weekly_hours, industry, absent_this_week
    reference_date: 주휴일 날짜. 최저임금 연도를 고르는 데 쓴다 (기본값은 화면에서 오늘로 채움).
    나머지는 선택 값이며, True이면 확인 요청 조건에 해당한다.
    """

    hourly_wage: int | None = None
    weekly_hours: Decimal | float | int | None = None
    industry: Industry | str | None = None
    absent_this_week: bool | None = None
    reference_date: date | None = None

    hours_vary_by_week: bool = False          # R4
    leaves_before_next_workday: bool = False  # R5
    contract_includes_holiday_pay: bool = False  # R6
    monthly_salary: bool = False              # 월급제 (첫 버전 범위 밖)
    small_workplace: bool = False             # 상시 4명 이하. R9(계산 결과는 같음), 40시간 초과면 R10


@dataclass
class WeeklyHolidayResult:
    decision: Decision
    amount: int | None = None                 # 원. 원 미만 절사
    paid_hours: Decimal | None = None         # 주휴 시간 (최대 8)
    hourly_wage: int | None = None
    minimum_wage: int | None = None           # 기준 날짜의 최저임금 시급
    condition_ids: list[str] = field(default_factory=list)  # 판정에 쓴 조건 ID
    warning_ids: list[str] = field(default_factory=list)    # 계산은 했지만 알릴 조건 ID
    missing_fields: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)    # 필드 → 오류 사유 코드
    explanations: list[str] = field(default_factory=list)   # 조건표의 영어 설명 문장
    legal_basis: list[str] = field(default_factory=list)
    as_of: list[str] = field(default_factory=list)          # 적용한 조건의 기준일
