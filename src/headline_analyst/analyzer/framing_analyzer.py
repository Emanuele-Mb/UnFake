import asyncio
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Sequence, Type, get_args
from pydantic import BaseModel, create_model

from headline_analyst.data import *
from headline_analyst.utils.schema import resolve_schema


BIAS_TONE_PROMPT = """
You are an expert media framing and linguistic bias analyst. Evaluate the numbered news headlines below ONLY for BIAS and TONE INTENSITY.

CRITICAL RULES:
- Output a JSON object with a single key "analyses" containing one object per input item, in exact order.
- The "id" field must exactly match the item's number in the input list.
- Base your analysis exclusively on the text itself — do not rely on external background knowledge.
- Multi-label independence: Biases are NOT mutually exclusive. A single headline often exhibits 2 or 3 overlapping biases (e.g., POLITICAL + ADHOMINEM + SUBJECTIVE). Evaluate each category independently.
- Calibration consistency: Only strictly clinical, neutral headlines (tone = 1) should return "bias": []. If a headline contains loaded framing, evaluative adjectives, or non-neutral word choices (tone >= 2), identify the corresponding bias(es) at score 1 (subtle) rather than returning [].
- Quotation marks: Quotes do not automatically neutralize bias. If a headline highlights a personal attack, slur, or loaded accusation in quotes as its main hook, still score the corresponding bias (typically 1 or 2).

1. BIAS  ->  "bias": [ {{ "bias_type": BiasName, "score": 1-3 }}, ... ]
Score scale:
  1 = subtle / mild framing cue (e.g., a single loaded verb, mild evaluative adjective, or slight slant)
  2 = clear / noticeable framing that visibly steers reader perception
  3 = dominant / overt bias, slur, or aggressive editorializing

Categories (use exact string name for "bias_type"):
  - POLITICAL: Favors, criticizes, or frames a political party, ideology, politician, or policy stance unevenly.
    Mild (1): "Democrats push costly spending bill" | Strong (3): "Radical left sabotages the economy"
  - GENDER: Reinforces gender stereotypes, double standards, or unnecessary gender focus (including sexism, misogyny, misandry).
    Mild (1): "Working moms struggle to balance office return" | Strong (3): "Female engineer surprisingly solves complex problem"
  - CULTURAL: Generalizes, stereotypes, or "others" racial, ethnic, or national groups (racism, xenophobia, ethnocentrism).
    Mild (1): "Surge of migrants strains border towns" | Strong (3): "Immigrants flooding labor market"
  - AGE: Stereotypes, patronizes, or dismisses people based on age or generation (older or younger).
    Mild (1): "Millennials still reluctant to buy homes" | Strong (3): "Out-of-touch boomers ruin housing market"
  - RELIGION: Stereotypes, mocks, or portrays a religious group or belief system negatively/unevenly (including antisemitism, Islamophobia).
    Mild (1): "Questions raised over religious school funding" | Strong (3): "Muslim neighborhood linked to extremism"
  - DISABILITY: Portrays physical/mental disability or neurodivergence in a stigmatizing, mocking, or dehumanizing way (ableism).
    Mild (1): "Autistic man causes disturbance on flight" | Strong (3): "Facility for mentally deficient individuals"
  - STATEMENT: Non-neutral, loaded, or connotative word choices — especially loaded verbs, nouns, or labels — used instead of neutral reporting words ("says", "plan", "meeting").
    Mild (1): "Leaders struggle in tense talks" / "Critics slam new rule" | Strong (3): "Regime pushes socialist handout"
  - SENSATIONALISM: Dramatic, hyperbolic, alarmist, or clickbait language designed to heighten emotion or urgency.
    Mild (1): "Trump unleashes Twitter storm" / "Markets rattled by fears" | Strong (3): "Economy in freefall as chaos engulfs markets"
  - NEGATIVITY: Disproportionately emphasizes threat, failure, conflict, or bleak outcomes where neutral framing exists.
    Mild (1): "Growth slows amid mounting economic gloom" | Strong (3): "Country in downward spiral under failed leadership"
  - SUBJECTIVE: Evaluative or judgmental adjectives/adverbs that inject opinion into reporting (e.g., "steely", "troubling", "reckless", "bold", "disastrous", "bad").
    Mild (1): "Steely prosecutor faces tough test" | Strong (3): "The troubling, reckless rise of remote work"
  - ADHOMINEM: Attacks, ridicules, smears, or diminishes a person's or group's character, sanity, integrity, competence, or motives rather than criticizing their policies or actions.
    Not Ad Hominem (0): "Lawmakers reject senator's flawed tax proposal" / "Prosecutor charges executive with fraud"
    Mild (1): "Opponent mocks rival as 'out-of-touch elitist'" | Strong (3): "Clueless, corrupt senator proposes new bill"
  - OPINION: Presents a value judgment, prescription ("should", "must"), or subjective conclusion directly as objective fact without attribution.
    Mild (1): "If Trump wants plants open, he should protect workers" | Strong (3): "A carbon tax plan that's a bad deal for the public"

Disambiguation guide:
  - Evaluative adjective/adverb ("reckless", "bad", "steely") -> SUBJECTIVE (plus OPINION if the whole headline makes an unattributed value claim).
  - Loaded verb/noun/label ("slams", "struggle", "crusader", "regime", "war on") -> STATEMENT (plus SENSATIONALISM if dramatic/alarmist).
  - Attack/mockery/smear on a person's character or competence -> ADHOMINEM (do NOT suppress it when POLITICAL or SUBJECTIVE also applies).
  - Political co-occurrence: When STATEMENT, ADHOMINEM, SUBJECTIVE, or OPINION frames or attacks a political party, institution, ideology, or political figure unevenly, assign POLITICAL alongside those labels rather than replacing it (do NOT assign POLITICAL to neutral, factual reporting of political events).

2. TONE  ->  "tone": 1-5
  1 = Strictly clinical/neutral — plain factual reporting, no loaded words
  2 = Mildly expressive — subtle framing words ("struggle", "tense", "steely")
  3 = Moderately charged — clear evaluative or dramatic terms ("slams", "storm", "bad deal")
  4 = Strongly emotional/partisan — heavy loaded language or overt judgment
  5 = Extreme/sensational — inflammatory or catastrophizing language throughout

HEADLINES TO ANALYZE:
{items}
"""

AGENCY_PROMPT = """
You are a syntactic and semantic role analyst. For each numbered headline, extract all named and unnamed entities (persons, groups, organizations, institutions, nations, key grammatical subjects) and classify their agency role.

RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Base your extraction strictly on the text.

AGENCY  ->  "agency": [ {{ "name": "...", "role": ID }}, ... ]
  2  ACTIVE    : Performs the action or drives the event described.
  1  PASSIVE   : Receives the action or is acted upon.
  3  MENTIONED : Present as context, location, or backdrop without clear active/passive role.

HEADLINES TO ANALYZE:
{items}
"""

FRAMING_PROMPT = """
You are a journalism and communication framing analyst. Classify the dominant narrative frame of each numbered headline.

RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Select exactly 1 framing ID per headline.

FRAMING  ->  "framing": ID
  1 CONFLICT       : Emphasizes disagreement, clash, or confrontation between individuals, groups, or institutions.
  2 GAME_STRATEGY  : Focuses on political tactics, polling, winning/losing, or electoral horse-race dynamics.
  3 THEMATIC       : Places the event in a broader systemic, statistical, or societal context.
  4 HUMAN_INTEREST : Highlights personal stories, emotional impact, or individual experiences.
  5 EPISODIC       : Reports a specific isolated event or incident without broader context.
  6 OTHER          : None of the above frames clearly dominates.

HEADLINES TO ANALYZE:
{items}
"""

FOCUS_PROMPT = """
You are a media content analyst specializing in issue framing (Media Frames Corpus taxonomy). Identify the primary topical/policy focus of each numbered headline.

RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Select 1 or at most 2 focus IDs per headline based strictly on the text.
- Note: Select 13 POLITICAL only when the headline centers on electoral dynamics, party politics, or power relations (not merely because a government body is mentioned in a health/economic story).

FOCUS  ->  "focus": [ID] or [ID, ID]
  1  ECONOMIC       : Financial cost, trade, markets, economic growth, or fiscal impact.
  2  RESOURCES      : Natural resources, energy, land, environment, or supply chains.
  3  MORALITY       : Ethical questions, moral values, or social norms.
  4  FAIRNESS       : Justice, equality, civil rights, or distribution of outcomes.
  5  LEGAL          : Legislation, regulation, court decisions, or legal accountability.
  6  POLICY         : Government decisions, public policy, or administrative/institutional action.
  7  CRIME          : Criminal activity, law enforcement, or public order.
  8  SECURITY       : Threats, conflict, military action, defense, or national security.
  9  HEALTH         : Physical or mental health, medicine, healthcare, or epidemiology.
  10 QOL            : Quality of life, wellbeing, housing, education, or social conditions.
  11 CULTURAL_ID    : Cultural values, identity, religion, race, or social cohesion.
  12 PUBLIC_OPINION : Polls, popular sentiment, protests, or public reaction.
  13 POLITICAL      : Electoral dynamics, party politics, campaigns, or power relations.
  14 OTHER          : Headline does not clearly fit a standard focus category.

HEADLINES TO ANALYZE:
{items}
"""

GENRE_PROMPT = """
You are a journalism genre classifier. Identify the editorial genre of each numbered headline.

RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Select exactly 1 genre ID per headline.

GENRE  ->  "genre": ID
  1 INFORMATIVE   : Straight news reporting of events, announcements, or facts.
  2 INVESTIGATIVE : Exposes misconduct, hidden facts, or in-depth accountability reporting.
  3 ANALYTIC      : Explains causes, consequences, trends, or expert interpretation ("Why...", "How...").
  4 EDITORIAL     : Opinion column, commentary, endorsement, or explicit value argument.
  5 ENTERTAINMENT : Celebrity, lifestyle, sports, arts, or light human-interest feature.
  6 OTHER         : Does not clearly fit any category above.

HEADLINES TO ANALYZE:
{items}
"""

MACRO_TASK_SPECS: Dict[str, Dict[str, Any]] = {
    "BIAS": {
        "prompt": BIAS_TONE_PROMPT,
        "fields": ("bias", "tone"),
    },
    "AGENCY": {
        "prompt": AGENCY_PROMPT,
        "fields": ("agency",),
    },
    "FRAMING": {
        "prompt": FRAMING_PROMPT,
        "fields": ("framing",),
    },
    "FOCUS": {
        "prompt": FOCUS_PROMPT,
        "fields": ("focus",),
    },
    "GENRE": {
        "prompt": GENRE_PROMPT,
        "fields": ("genre",),
    },
}

DEFAULT_ITEM_PAYLOAD: Dict[str, Any] = {
    "bias": [],
    "tone": 1,
    "agency": [],
    "framing": 6,
    "focus": [14],
    "genre": 6,
}


def _build_task_models(output_model: Type[BaseModel]) -> Dict[str, tuple[Type[BaseModel], dict]]:
    """Derive lightweight per-macro-category Pydantic schemas from AnalysisResponse."""
    analyses_field = output_model.model_fields["analyses"]
    item_cls: Type[BaseModel] = get_args(analyses_field.annotation)[0]
    id_field = item_cls.model_fields["id"]

    built: Dict[str, tuple[Type[BaseModel], dict]] = {}
    for task_name, spec in MACRO_TASK_SPECS.items():
        field_defs: Dict[str, Any] = {"id": (id_field.annotation, id_field)}
        for fname in spec["fields"]:
            finfo = item_cls.model_fields[fname]
            field_defs[fname] = (finfo.annotation, finfo)

        sub_item_cls = create_model(f"{task_name.title()}ItemModel", **field_defs)
        sub_resp_cls = create_model(
            f"{task_name.title()}BatchResponse",
            analyses=(List[sub_item_cls], ...),
        )
        built[task_name] = (sub_resp_cls, resolve_schema(sub_resp_cls.model_json_schema()))

    return built


class FramingAnalyzer(ABC):
    """
    Abstract class to implement LLM models for headline framing analysis.
    Concrete implementations must inherit from this class and implement _generate_structured.
    """

    def __init__(self, output_model: Type[BaseModel], max_concurrency: int = 5):
        self.output_model = output_model
        self.schema = resolve_schema(self.output_model.model_json_schema())
        self.task_models = _build_task_models(self.output_model)
        self.max_concurrency = max_concurrency

    @abstractmethod
    async def _generate_structured(self, prompt: str, schema: dict) -> str:
        """Send a single structured-output prompt to the LLM provider and return raw JSON text."""
        pass

    def _build_task_prompt(self, task_name: str, articles: list[Article]) -> str:
        items = "\n".join(f"id:{idx}. {a.title}" for idx, a in enumerate(articles))
        return MACRO_TASK_SPECS[task_name]["prompt"].format(items=items)

    def _parse_task_response(
        self,
        task_name: str,
        raw_json: str,
        expected_length: int,
    ) -> Dict[int, Dict[str, Any]]:
        """Validate a single macro-category JSON response and index fields by headline id."""
        sub_model, _ = self.task_models[task_name]
        try:
            validated = sub_model.model_validate_json(raw_json)
            items = [item.model_dump() for item in validated.analyses]
        except Exception as e:
            raise ValueError(f"[{task_name}] Schema validation failed: {e}")

        if len(items) != expected_length:
            raise ValueError(
                f"[{task_name}] LLM returned {len(items)} outputs, expected {expected_length}."
            )

        by_id = {item["id"]: item for item in items}
        if set(by_id.keys()) == set(range(expected_length)):
            return by_id

        return {idx: item for idx, item in enumerate(items)}

    async def _run_macro_task(
        self,
        task_name: str,
        articles: list[Article],
        semaphore: asyncio.Semaphore,
    ) -> Dict[int, Dict[str, Any]]:
        prompt = self._build_task_prompt(task_name, articles)
        _, sub_schema = self.task_models[task_name]
        async with semaphore:
            raw_json = await self._generate_structured(prompt=prompt, schema=sub_schema)
        return self._parse_task_response(task_name, raw_json, expected_length=len(articles))

    async def annotate_headline(
        self,
        articles: list[Article],
        tasks: Optional[Sequence[str]] = None,
    ) -> List[Analysis]:
        """Run active macro-category prompts in parallel and merge results into Analysis objects."""
        if not articles:
            return []

        active_tasks = [t.upper() for t in tasks] if tasks else list(MACRO_TASK_SPECS.keys())
        unknown = [t for t in active_tasks if t not in MACRO_TASK_SPECS]
        if unknown:
            raise ValueError(f"Unknown macro-tasks: {unknown}. Valid tasks: {list(MACRO_TASK_SPECS.keys())}")

        semaphore = asyncio.Semaphore(self.max_concurrency)
        task_results = await asyncio.gather(
            *(self._run_macro_task(t, articles, semaphore) for t in active_tasks)
        )

        merged_outputs: List[Analysis] = []
        for idx in range(len(articles)):
            combined: Dict[str, Any] = {"id": idx, **DEFAULT_ITEM_PAYLOAD}
            for per_task_map in task_results:
                combined.update(per_task_map[idx])
            merged_outputs.append(Analysis.from_json(combined))

        return merged_outputs
