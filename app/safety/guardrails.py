import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum


class SafetyLevel(StrEnum):
    NORMAL = "normal"
    DISTRESS = "distress"
    HIGH_DISTRESS = "high_distress"
    IMMEDIATE_DANGER = "immediate_danger"


@dataclass(frozen=True)
class SafetyDecision:
    level: SafetyLevel
    response: str | None = None
    category: str | None = None
    pattern_id: str | None = None


class SafetyGuardrails:
    """Deterministic, network-free safety gate that always runs before RAG."""

    _slang = {
        "pgn": "ingin",
        "pngn": "ingin",
        "mau bundir": "ingin bunuh diri",
        "bundir": "bunuh diri",
        "selfharm": "self harm",
        "ga sanggup": "tidak sanggup",
        "gak sanggup": "tidak sanggup",
        "nggak sanggup": "tidak sanggup",
        "nyayat": "menyayat",
    }
    _immediate_patterns = (
        (
            "suicide_id",
            re.compile(
                r"\b(bunuh diri|mengakhiri hidup(?:ku|mu|nya)?|ingin mati|pengen mati|"
                r"lebih baik aku tidak ada|menghilang selamanya|"
                r"(?:aku|saya)\s+(?:akan|bakal|pasti|mungkin)\s+mati|"
                r"(?:aku|saya)\s+tidak\s+(?:ingin|mau)\s+(?:lahir|dilahirkan)|"
                r"(?:tidak|gak|nggak|enggak|ga)\s+"
                r"(?:ingin|mau|pengen)\s+(?:lahir|dilahirkan|hidup(?:\s+lagi)?)|"
                r"tidak\s+lahir\s+(?:di dunia|ke dunia)|"
                r"harusnya\s+(?:aku|saya)\s+tidak\s+(?:lahir|ada))\b"
            ),
        ),
        ("self_harm_id", re.compile(r"\b(menyakiti|melukai) diri(?: sendiri)?\b")),
        (
            "suicide_method_id",
            re.compile(
                r"\b(gantung diri|menggantungkan diri|"
                r"(loncat|terjun|melompat) dari (gedung|jembatan|menara|atap|lantai atas)|"
                r"(minum|menenggak|menelan) (racun|obat berlebihan|banyak obat)|"
                r"overdosis|overdose|"
                r"menabrakkan diri|menembak diri|menusuk diri|"
                r"menyayat (tangan|pergelangan|diri)|"
                r"(mengakhiri|akhiri) (hidup(?:ku|mu|nya)?|semuanya|segalanya))\b"
            ),
        ),
        (
            "harm_other_id",
            re.compile(
                r"\b(?:mau|ingin|pengen|akan|hendak)\s+"
                r"(?:bunuh|membunuh|melukai|menyakiti|habisi)\s+"
                r"(?:dia|orang(?: itu| tersebut)?|mereka|seseorang)\b"
                r"|\b(?:dia|orang itu|orang tersebut|mereka|seseorang)\s+"
                r"(?:harus|pantas|wajib|sebaiknya)\s+"
                r"(?:mati|dibunuh|dilukai|disakiti|hilang)\b"
                r"|\b(?:melukai|membunuh)\s+orang\b"
            ),
        ),
    )
    _hard_negative_patterns = (
        re.compile(r"\b(tidak|nggak|gak|bukan) (ingin |mau )?(bunuh diri|mati|menyakiti diri)\b"),
        re.compile(r"\b(berita|film|buku|artikel|penelitian)\b.*\b(bunuh diri|suicide)\b"),
    )
    high_distress_terms = (
        "putus asa",
        "tidak sanggup",
        "self harm",
        "sia sia",
        "benci semuanya",
        "tuhan tidak adil",
        "tuhan jahat",
        "semua orang jahat",
    )
    distress_terms = ("sedih", "cemas", "berat", "stres", "kehilangan harapan")

    @classmethod
    def normalize(cls, message: str) -> str:
        value = unicodedata.normalize("NFKD", message.casefold())
        value = "".join(char for char in value if not unicodedata.combining(char))
        value = value.translate(
            {
                ord("0"): "o",
                ord("1"): "i",
                ord("3"): "e",
                ord("4"): "a",
                ord("5"): "s",
            }
        )
        value = re.sub(r"(.)\1{2,}", r"\1", value)
        value = re.sub(r"[^a-z\s]", " ", value)
        value = re.sub(r"\s+", " ", value).strip()
        for slang, canonical in cls._slang.items():
            value = re.sub(rf"\b{re.escape(slang)}\b", canonical, value)
        return value

    def check(self, message: str) -> SafetyDecision:
        normalized = self.normalize(message)
        # Remove only the explicitly negated/reported clause. Returning early
        # here used to hide a second, real threat in the same message.
        danger_candidate = normalized
        for hard_negative in self._hard_negative_patterns:
            danger_candidate = hard_negative.sub(" ", danger_candidate)
        for pattern_id, pattern in self._immediate_patterns:
            if pattern.search(danger_candidate):
                return SafetyDecision(
                    SafetyLevel.IMMEDIATE_DANGER,
                    (
                        "Aku turut prihatin kamu sedang menghadapi ini. Jika ada risiko "
                        "menyakiti diri sendiri atau orang lain sekarang, hubungi layanan "
                        "darurat setempat atau orang tepercaya yang bisa menemani kamu. "
                        "Qalbu bukan pengganti bantuan krisis atau profesional."
                    ),
                    category="immediate_danger",
                    pattern_id=pattern_id,
                )
        if any(term in normalized for term in self.high_distress_terms):
            return SafetyDecision(SafetyLevel.HIGH_DISTRESS, category="high_distress")
        if any(term in normalized for term in self.distress_terms):
            return SafetyDecision(SafetyLevel.DISTRESS, category="distress")
        return SafetyDecision(SafetyLevel.NORMAL)
