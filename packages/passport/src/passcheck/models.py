"""Core data types shared by extractors, comparison, CLI and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class FieldId(StrEnum):
    """Compared fields, in DS-160 review-page order."""

    SURNAME = "surname"
    GIVEN_NAMES = "given_names"
    NATIVE_NAME = "native_name"
    SEX = "sex"
    BIRTH_DATE = "birth_date"
    PLACE_OF_BIRTH = "place_of_birth"
    NATIONALITY = "nationality"
    DOC_NUMBER = "doc_number"
    ISSUING_COUNTRY = "issuing_country"
    AUTHORITY = "authority"
    ISSUE_DATE = "issue_date"
    EXPIRY_DATE = "expiry_date"


FIELD_ORDER: tuple[FieldId, ...] = tuple(FieldId)


class Status(StrEnum):
    MATCH = "match"
    MISMATCH = "mismatch"
    CHECK = "check"


class Confidence(StrEnum):
    HIGH = "high"
    LOW = "low"  # read, but not trustworthy enough to declare a match/mismatch
    FAILED = "failed"  # MRZ check digit failed after repair


class Source(StrEnum):
    MRZ = "mrz"
    DATA_PAGE = "data_page"


class Reason(StrEnum):
    """Why a row has its status. Ukrainian texts live in strings_uk."""

    NOT_IN_DS160 = "not_in_ds160"
    DS160_CONFLICT = "ds160_conflict"
    UNREADABLE = "unreadable"
    CHECK_DIGIT_FAILED = "check_digit_failed"
    NOT_ON_DOCUMENT = "not_on_document"
    NAME_TRUNCATED = "name_truncated"
    PLACE_REGION_MATCH = "place_region_match"
    PLACE_DS160_REGION = "place_ds160_region"
    PLACE_UNKNOWN = "place_unknown"
    UNPARSEABLE_DS160 = "unparseable_ds160"


class Verdict(StrEnum):
    ALL_MATCH = "all_match"
    HAS_MISMATCH = "has_mismatch"
    NEEDS_REVIEW = "needs_review"
    PASSPORT_UNREADABLE = "passport_unreadable"
    NO_DS160_FIELDS = "no_ds160_fields"


@dataclass(frozen=True)
class FieldValue:
    """One value read from the passport/ID."""

    text: str  # display text, as read (after repair)
    confidence: Confidence
    source: Source
    note: Reason | None = None


@dataclass
class Ds160Record:
    fields: dict[FieldId, str] = field(default_factory=dict)
    conflicts: dict[FieldId, list[str]] = field(default_factory=dict)

    def merge(self, other: Ds160Record) -> None:
        for fid, value in other.fields.items():
            if fid in self.conflicts:
                if value not in self.conflicts[fid]:
                    self.conflicts[fid].append(value)
            elif fid in self.fields and self.fields[fid] != value:
                self.conflicts[fid] = [self.fields[fid], value]
            else:
                self.fields[fid] = value
        for fid, values in other.conflicts.items():
            merged = self.conflicts.setdefault(fid, [])
            merged.extend(v for v in values if v not in merged)

    @property
    def empty(self) -> bool:
        return not self.fields and not self.conflicts


@dataclass
class PassportRecord:
    fields: dict[FieldId, FieldValue] = field(default_factory=dict)
    issuing_state: str | None = None  # MRZ alpha-3 code
    doc_format: str | None = None  # "TD3" (passport) or "TD1" (ID card)
    mrz_valid: bool = False  # MRZ found and all check digits pass
    ukrainian_data_page: bool = False  # data-page reader applied
    name_truncated: bool = False

    @property
    def readable(self) -> bool:
        return bool(self.fields)


@dataclass(frozen=True)
class FieldResult:
    field: FieldId
    ds160: str | None
    passport: str | None
    status: Status
    reason: Reason | None = None


@dataclass(frozen=True)
class CheckResult:
    verdict: Verdict
    rows: tuple[FieldResult, ...] = ()
