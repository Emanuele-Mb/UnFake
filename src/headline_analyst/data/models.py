from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Dict, Literal
from pydantic import BaseModel, Field, field_validator

# ---------------- ENUMS -------------------------- #

class Bias(Enum):
    POLITICAL = 1
    GENDER = 2
    CULTURAL = 3
    AGE = 4
    RELIGION = 5
    DISABILITY = 6
    STATEMENT = 7
    SENSATIONALISM = 8
    NEGATIVITY = 9
    SUBJECTIVE = 10
    ADHOMINEM = 11
    OPINION = 12


BiasName = Literal[
    "POLITICAL",
    "GENDER",
    "CULTURAL",
    "AGE",
    "RELIGION",
    "DISABILITY",
    "STATEMENT",
    "SENSATIONALISM",
    "NEGATIVITY",
    "SUBJECTIVE",
    "ADHOMINEM",
    "OPINION",
]


class CharacterRole(Enum):
    HERO = 1
    VILLAIN = 2
    VICTIM = 3
    BENEFICIARY = 4
    NEUTRAL = 5


CharacterRoleName = Literal[
    "HERO",
    "VILLAIN",
    "VICTIM",
    "BENEFICIARY",
    "NEUTRAL",
]


class GenericFraming(Enum):
    CONFLICT = 1
    GAME_STRATEGY = 2
    THEMATIC = 3
    HUMAN_INTEREST = 4
    EPISODIC = 5
    OTHER = 6


class Focus(Enum):
    ECONOMIC = 1
    RESOURCES = 2
    MORALITY = 3
    FAIRNESS = 4
    LEGAL = 5
    POLICY = 6
    CRIME = 7
    SECURITY = 8
    HEALTH = 9
    QOL = 10
    CULTURAL_ID = 11
    PUBLIC_OPINION = 12
    POLITICAL = 13
    OTHER = 14


class Stance(Enum):
    FAVOR = 1
    AGAINST = 2
    NEUTRAL = 3


StanceName = Literal[
    "FAVOR",
    "AGAINST",
    "NEUTRAL",
]


class EmotionsEnum(Enum):
    ADMIRATION = 1
    AMUSEMENT = 2
    ANGER = 3
    ANNOYANCE = 4
    APPROVAL = 5
    CARING = 6
    CONFUSION = 7
    CURIOSITY = 8
    DESIRE = 9
    DISAPPOINTMENT = 10
    DISAPPROVAL = 11
    DISGUST = 12
    EMBARASSMENT = 13
    EXCITEMENT = 14
    FEAR = 15
    GRATITUDE = 16
    GRIEF = 17
    JOY = 18
    LOVE = 19
    NERVOUSNESS = 20
    OPTIMISM = 21
    PRIDE = 22
    REALIZATION = 23
    RELIEF = 24
    REMORSE = 25
    SADNESS = 26
    SURPRISE = 27
    NEUTRAL = 28


# ---------------- DATA CLASSES -------------------- #

@dataclass(frozen=True)
class Article:
    title: str
    source: str
    query_origin: str
    published_at: datetime | None = None
    url: str = ""
    description: str | None = None
    content: str | None = None

    def __str__(self):
        return f"{self.title}, source='{self.source}', query_origin='{self.query_origin}' - URL : {self.url}"

    def __repr__(self):
        return self.__str__()


@dataclass(frozen=True)
class CharacterRoleItem:
    entity: str
    role: CharacterRole

    def __str__(self):
        return f"{self.entity} [{self.role.name}]"

    def __repr__(self):
        return self.__str__()


@dataclass(frozen=True)
class StanceAnalysis:
    target: str
    stance: Stance
    attributed: bool = False

    def __str__(self):
        attr = " (attributed)" if self.attributed else ""
        target_str = f" -> '{self.target}'" if self.target else ""
        return f"{self.stance.name}{target_str}{attr}"

    def __repr__(self):
        return self.__str__()


@dataclass(frozen=True)
class Emotion:
    label: EmotionsEnum
    score: float

    def __str__(self):
        return f"{self.label.name} (score : {self.score:.2f})"

    def __repr__(self):
        return self.__str__()


@dataclass
class Analysis:
    headline_index: int
    biases: Dict[Bias, int]
    character_roles: List[CharacterRoleItem]
    frame: GenericFraming
    focus: List[Focus]
    stance: StanceAnalysis
    tone_intensity: int
    emotions: List[Emotion] = field(default_factory=list)

    @classmethod
    def _parse_bias_key(cls, raw_key) -> Bias | None:
        if isinstance(raw_key, Bias):
            return raw_key
        if isinstance(raw_key, int) and 1 <= raw_key <= len(Bias):
            return Bias(raw_key)
        if isinstance(raw_key, str):
            cleaned = raw_key.strip().upper()
            if cleaned.isdigit() and 1 <= int(cleaned) <= len(Bias):
                return Bias(int(cleaned))
            if cleaned in Bias.__members__:
                return Bias[cleaned]
        return None

    @classmethod
    def _parse_character_role(cls, raw_role) -> CharacterRole:
        if isinstance(raw_role, CharacterRole):
            return raw_role
        if isinstance(raw_role, int) and 1 <= raw_role <= len(CharacterRole):
            return CharacterRole(raw_role)
        if isinstance(raw_role, str):
            cleaned = raw_role.strip().upper()
            if cleaned.isdigit() and 1 <= int(cleaned) <= len(CharacterRole):
                return CharacterRole(int(cleaned))
            if cleaned in CharacterRole.__members__:
                return CharacterRole[cleaned]
        return CharacterRole.NEUTRAL

    @classmethod
    def _parse_stance(cls, raw_stance) -> Stance:
        if isinstance(raw_stance, Stance):
            return raw_stance
        if isinstance(raw_stance, int) and 1 <= raw_stance <= len(Stance):
            return Stance(raw_stance)
        if isinstance(raw_stance, str):
            cleaned = raw_stance.strip().upper()
            if cleaned.isdigit() and 1 <= int(cleaned) <= len(Stance):
                return Stance(int(cleaned))
            if cleaned in Stance.__members__:
                return Stance[cleaned]
        return Stance.NEUTRAL

    @classmethod
    def from_json(cls, data: dict):
        """Parses the Schema JSON format into an Analysis object."""
        raw_bias = data.get("bias", [])
        biases: Dict[Bias, int] = {}

        if isinstance(raw_bias, dict):
            for k, v in raw_bias.items():
                b_enum = cls._parse_bias_key(k)
                if b_enum is not None:
                    biases[b_enum] = int(v)
        else:
            for item in raw_bias:
                raw_key = item.get("bias_type") if "bias_type" in item else item.get("bias_id")
                b_enum = cls._parse_bias_key(raw_key)
                if b_enum is not None:
                    biases[b_enum] = int(item["score"])

        character_roles = [
            CharacterRoleItem(
                entity=str(r.get("entity", "")).strip(),
                role=cls._parse_character_role(r.get("role")),
            )
            for r in data.get("character_roles", [])
            if str(r.get("entity", "")).strip()
        ]

        raw_stance = data.get("stance") or {}
        if isinstance(raw_stance, dict):
            stance_obj = StanceAnalysis(
                target=str(raw_stance.get("target", "")).strip(),
                stance=cls._parse_stance(raw_stance.get("stance")),
                attributed=bool(raw_stance.get("attributed", False)),
            )
        else:
            stance_obj = StanceAnalysis(target="", stance=Stance.NEUTRAL, attributed=False)

        return cls(
            headline_index=data["id"],
            biases=biases,
            character_roles=character_roles,
            frame=GenericFraming(data["framing"]),
            focus=[Focus(int(k)) for k in data["focus"]],
            stance=stance_obj,
            tone_intensity=data["tone"],
            emotions=[],
        )


# ------------------- CLASSES FOR THE FORMATTING OF JSON OUTPUTS ------------------------- #

class BiasModel(BaseModel):
    bias_type: BiasName = Field(description="Exact bias category name")
    score: int = Field(description="Intensity score (1: subtle/mild, 2: noticeable, 3: dominant)")


class CharacterRoleModel(BaseModel):
    entity: str = Field(description="Name of the key actor or entity detected in the headline")
    role: CharacterRoleName = Field(
        description="Narrative Policy Framework role: HERO, VILLAIN, VICTIM, BENEFICIARY, or NEUTRAL"
    )


class StanceModel(BaseModel):
    target: str = Field(
        description="Main subject, policy, entity, or event evaluated in the headline (1-5 words)"
    )
    stance: StanceName = Field(description="Headline stance toward the target: FAVOR, AGAINST, or NEUTRAL")
    attributed: bool = Field(
        description="True if FAVOR/AGAINST stance is explicitly attributed to a cited/quoted third party; False otherwise"
    )


class AnalysisItem(BaseModel):
    id: int = Field(description="The index of the headline")
    bias: List[BiasModel] = Field(
        description="List of detected biases and scores (1-3). Empty [] only if strictly neutral."
    )
    character_roles: List[CharacterRoleModel] = Field(
        description="List of max 4 key entities and their narrative roles.",
        max_length=4,
    )
    framing: int = Field(description="GenericFraming Enum ID (1-6)")
    focus: List[int] = Field(description="List of max 2 Focus IDs (1-14)", max_length=2)
    stance: StanceModel = Field(description="Target and stance polarity of the headline")
    tone: int = Field(description="Tone intensity score 1-5")

    @field_validator("focus", mode="before")
    @classmethod
    def truncate_focus(cls, v):
        if isinstance(v, list) and len(v) > 2:
            return v[:2]
        return v

    @field_validator("character_roles", mode="before")
    @classmethod
    def truncate_character_roles(cls, v):
        if isinstance(v, list) and len(v) > 4:
            return v[:4]
        return v


class AnalysisResponse(BaseModel):
    analyses: List[AnalysisItem]
