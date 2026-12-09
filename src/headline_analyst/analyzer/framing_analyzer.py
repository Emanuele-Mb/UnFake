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
- Multi-label independence: Biases are NOT mutually exclusive. A single headline often exhibits 2 or 3 overlapping biases (e.g., POLITICAL + ADHOMINEM + SUBJECTIVE, or SUBJECTIVE + OPINION). Evaluate each category independently rather than letting a general label (POLITICAL or STATEMENT) suppress a more specific one (ADHOMINEM, OPINION, SENSATIONALISM, SUBJECTIVE).
- Calibration & escalation consistency: Only strictly clinical, neutral headlines (tone = 1) should return "bias": []. A single subtle framing cue (tone = 2) scores 1; multiple loaded cues or clear value judgment (tone = 3) score 2; overt slurs, direct personal insults, or aggressive editorializing (tone >= 4) score 3 on the dominant bias.
- Quotation marks: Quotes and scare quotes do not neutralize bias. If a headline highlights a personal insult, moral condemnation, or loaded accusation in quotes as its main hook, still score the corresponding bias(es).

1. BIAS  ->  "bias": [ {{ "bias_type": BiasName, "score": 1-3 }}, ... ]
Score scale:
  1 = subtle / mild framing cue (a single loaded word, mild evaluative qualifier, or subtle slant)
  2 = clear / noticeable framing that visibly steers reader perception (multiple loaded cues or clear judgment)
  3 = dominant / overt bias, direct personal insult/slur, or aggressive editorializing

Categories (use exact string name for "bias_type"):
  - POLITICAL: Favors, criticizes, or frames a political party, ideology, politician, or policy stance unevenly, or uses unnecessary partisan framing.
    Mild (1): "Democrats push costly spending bill" / "GOP faces heat over border vote" | Strong (3): "Radical left sabotages the economy"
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
  - STATEMENT: Non-neutral, loaded, or connotative word choices — especially loaded verbs, framing nouns, or labels — used instead of neutral reporting words ("says", "plan", "meeting").
    Mild (1): "Leaders struggle in tense talks" / "Rare harmony in climate deal" | Strong (3): "Regime pushes socialist handout"
  - SENSATIONALISM: Dramatic, hyperbolic, theatrical, alarmist, or clickbait language designed to heighten emotion or urgency (e.g., "spectacle", "treacherous", "cruel choice", "bloody end", "freefall").
    Mild (1): "Trump unleashes Twitter storm" / "Markets rattled by fears" | Strong (3): "Economy in freefall as chaos engulfs markets"
  - SUBJECTIVE: Evaluative, judgmental, or emotionally colored qualifiers, adjectives, adverbs, or framing nouns that inject value judgment into reporting (e.g., "steely", "troubling", "reckless", "disastrous", "botched", "immoral", "protectionism").
    Mild (1): "Steely prosecutor faces tough test" / "Stocks subdued by protectionism" | Strong (3): "The troubling, reckless rise of remote work"
  - ADHOMINEM: Attacks, ridicules, smears, or undermines a person's or group's character, sanity, morality, integrity, competence, or motives rather than criticizing their policies or actions.
    Not Ad Hominem (0): "Lawmakers reject senator's flawed tax proposal" / "Prosecutor charges executive with fraud"
    Mild (1): "Opponent mocks rival as 'out-of-touch elitist'" | Strong (3): "'You are a disgrace': Officials accused of racism" / "Clueless, corrupt senator proposes bill"
  - OPINION: Presents a value judgment, prescription ("should", "must"), imperative call to action ("Save the..."), rhetorical conclusion, or subjective editorial thesis/metaphor directly as objective fact without attribution.
    Mild (1): "Save the Germs" / "Olympic ban adds to Russia's culture of grievances" | Strong (3): "A carbon tax plan that's a bad deal for the public"

Disambiguation & co-occurrence guide:
  - Evaluative qualifier/adjective/noun ("reckless", "immoral", "protectionism", "fiasco") -> SUBJECTIVE (co-assign STATEMENT when it replaces a neutral term, and co-assign OPINION if the headline states an unattributed editorial conclusion or metaphor).
  - Loaded verb/noun/label ("slams", "struggle", "rare harmony", "regime") -> STATEMENT (co-assign SUBJECTIVE when value-laden, and SENSATIONALISM when dramatic/theatrical like "spectacle" or "treacherous").
  - Direct insult, slur, or attack on character/integrity ("disgrace", "corrupt", "acrobat") -> ADHOMINEM at score 2-3 (co-assign POLITICAL if targeting a political actor, without suppressing ADHOMINEM).
  - Political co-occurrence: When STATEMENT, ADHOMINEM, SUBJECTIVE, or OPINION frames, labels, or attacks a political party, institution, ideology, or political figure unevenly, assign POLITICAL alongside those labels rather than replacing them (do NOT assign POLITICAL to purely clinical, neutral reporting of political events).

2. TONE  ->  "tone": 1-5
  1 = Strictly clinical/neutral — plain factual reporting, no loaded words
  2 = Mildly expressive — single subtle framing word ("struggle", "tense", "steely")
  3 = Moderately charged — clear evaluative or dramatic terms ("slams", "spectacle", "bad deal", "botched")
  4 = Strongly emotional/partisan — heavy loaded language, direct insult, or overt editorial thesis
  5 = Extreme/sensational — inflammatory or catastrophizing language throughout

HEADLINES TO ANALYZE:
{items}
"""

CHARACTER_ROLES_PROMPT = """
You are a computational narrative analyst specializing in the Narrative Policy Framework (NPF). For each numbered headline, extract the key actors/entities (up to 4: persons, groups, institutions, organizations, or nations) and classify the narrative role assigned to each by the headline's framing.

CRITICAL RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Base your classification strictly on how the headline itself portrays each entity — never rely on external reputation or world knowledge.
- ANTI-OVERLABELING RULE: Do NOT force HERO or VILLAIN onto straight factual reporting. If an entity is presented neutrally as a factual actor, spokesperson, official, or backdrop without moral praise, blame, harm, or benefit, assign NEUTRAL.
- Return at most 4 entities per headline, ordered by centrality. Return [] only if no concrete actors/entities appear.

CHARACTER_ROLES  ->  "character_roles": [ {{ "entity": "...", "role": RoleName }}, ... ]
Use exact string name for "role":
  - HERO        : Portrayed as solving a crisis, rescuing/protecting others, showing integrity/courage, or taking morally praised action.
  - VILLAIN     : Portrayed as causing harm, threatening stability, attacking, abusing power, acting corruptly/unfairly, or deserving blame.
  - VICTIM      : Portrayed as suffering harm, loss, displacement, injustice, or direct threat from an event, crisis, or another actor.
  - BENEFICIARY : Portrayed as receiving relief, gains, protection, funding, or positive outcomes from a policy, event, or hero.
  - NEUTRAL     : Mentioned factually (official action, statement, vote, talks, or context) with no clear moral/narrative valence.

CONTRASTIVE EXAMPLES:
- "Senate votes 54-46 to pass annual defense budget" -> Senate: NEUTRAL
- "Firefighters rescue three children trapped in downtown blaze" -> Firefighters: HERO; three children: VICTIM
- "New tax rebate brings relief to struggling working families" -> struggling working families: BENEFICIARY
- "Tech giant accused of exploiting teen users for profit" -> Tech giant: VILLAIN; teen users: VICTIM
- "ECB's Lane says 'too early to tell' impact of war" -> ECB's Lane: NEUTRAL

HEADLINES TO ANALYZE:
{items}
"""

FRAMING_PROMPT = """
You are a journalism and communication framing analyst (Iyengar / Semetko & Valkenburg generic framing taxonomy). Classify the single dominant narrative frame of each numbered headline or search result title.

CRITICAL RULES:
- Output JSON with key "analyses" containing one object per input item in exact order, matching "id".
- Select the SINGLE most dominant framing ID per item based strictly on the text.
- ANTI-UMBRELLA RULE: Do NOT use 3 THEMATIC or 5 EPISODIC as default catch-alls. Reserve 3 THEMATIC strictly for public affairs, policy, macro-trends, or science/health analysis; use 5 EPISODIC for standalone concrete news events and short-term weather/entertainment updates; use 6 OTHER in final fallback for non-journalistic web/SERP artifacts.

DECISION PRIORITY (Evaluate strictly in this order):
  1 CONFLICT       : Emphasizes direct confrontation, clash, dismissal/rebuttal, lawsuit, criminal/ethics accusation, protest, strike, backlash, or sharp dispute between opposing actors, parties, or institutions (overrides GAME_STRATEGY and THEMATIC whenever overt clash or accusation is present).
  2 GAME_STRATEGY  : Focuses on non-clash political/institutional power checks ("Congress can check..."), campaign/PR tactics, polling, exploratory political/corporate moves ("exploring whether...", strategic investments), forward-looking political outlooks ("first 100 days"), or head-to-head competitive matchups/rankings ("X vs Y", sports/market competition).
  4 HUMAN_INTEREST : Focuses on specific people, biographies, obituaries ("Dies at 86"), celebrity/fashion/dating/lifestyle pieces, travel getaways, human tragedies, civilian death tolls, missing-person/wreckage searches, disaster rescues, or local community fundraisers/milestones.
  3 THEMATIC       : Frames a public issue at a broad, systemic, or policy level — legislation, government regulation, public health/science/environment, macro-economic/industry trends, or serious editorial opinion essays on public affairs (do NOT assign to local weather forecasts, single-crash updates, lifestyle/fashion tips, or product reviews).
  5 EPISODIC       : Reports a standalone, concrete single news event, crime, arrest, court ruling, short-term/local weather forecast, single-incident explainer ("Here's what we know" about a crash), TV/film production or premiere update, or single-game sports summary.
  6 OTHER          : Residual fallback for non-journalistic web/SERP items — hardware/commercial product reviews and deals, consumer ranking listicles ("best to worst"), newsroom staff announcements, institutional tools/landing pages, Substack/personal newsletter headers, bare verb-less topic/entity labels ("First Lady Melania Trump"), or raw navigation/feed banners.

CONTRASTIVE EXAMPLES:
- "Aid experts dismiss leader's foreign spending claim" -> 1 (overt clash/rebuttal overrides game strategy)
- "Congress can check the president on foreign policy" -> 2 (institutional power leverage without overt clash)
- "iPhone SE 4 vs iPhone 14: Future versus past" -> 2 (head-to-head competitive comparison)
- "The best winter weekend getaways from NYC" -> 4 (travel/lifestyle human-interest)
- "Wreckage of missing commuter plane found with no survivors" -> 4 (human tragedy/search outcome overrides episodic)
- "House panel approves new federal safety standards for medical devices" -> 3 (public policy/regulatory substance)
- "Largest winter storm in decades takes aim on Kansas City this weekend" -> 5 (short-term regional weather forecast)
- "BOSGAME U56 Mini PC review" -> 6 (commercial hardware review)

HEADLINES TO ANALYZE:
{items}
"""

FOCUS_PROMPT = """
You are a media content analyst specializing in issue framing (Media Frames Corpus taxonomy). Identify the primary topical/policy focus of each numbered headline.

CRITICAL RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Return 1 ID (preferred when one frame dominates) or at most 2 IDs: "focus": [PRIMARY_ID] or [PRIMARY_ID, SECONDARY_ID].
- RANKING ORDER MATTERS: focus[0] MUST be the single most central frame of the headline. Include focus[1] ONLY if a distinct secondary frame is explicitly present.

DISAMBIGUATION & RANKING RULES:
- 6 POLICY vs Sector Focus: Put 6 POLICY in focus[0] (and the target sector in focus[1]) when the headline's main subject/action is a government body, legislature, or regulator proposing, passing, or debating a law, ban, or program (e.g., "FDA proposes new tobacco rules" -> [6, 9]). Put the sector in focus[0] when the headline reports the real-world phenomenon, study, or impact itself (e.g., "Smoking rates drop among teens" -> [9]).
- 5 LEGAL vs 6 POLICY: Reserve 5 LEGAL as primary for courts, judges, lawsuits, constitutional review, or judicial rulings (use 6 POLICY for legislative bills and agency rules).
- 3 MORALITY vs 11 CULTURAL_ID: Use 3 MORALITY as primary for ethical debates, religious doctrine, sanctity of life, or moral/social norms around marriage, abortion, or capital punishment. Reserve 11 CULTURAL_ID for ethnic, racial, national, or linguistic heritage, demographic identity, and cultural assimilation.
- 4 FAIRNESS: Use as primary when equal civil rights, discrimination, racial profiling, or equal legal status are the explicit focus.
- 10 QOL: Use as primary when housing, schools/education, family life, neighborhood conditions, or everyday wellbeing are central.

FOCUS  ->  "focus": [ID] or [ID, ID]
  1  ECONOMIC       : Financial cost, prices, taxes, jobs, trade, markets, economic growth, or fiscal burden.
  2  RESOURCES      : Physical supply, scarcity, capacity, infrastructure, land, water, or energy extraction/grid limits.
  3  MORALITY       : Ethical questions, religious beliefs, sanctity of life, or moral/social norms.
  4  FAIRNESS       : Civil rights, equality, discrimination, racial profiling, marriage/voting equality, or fair treatment.
  5  LEGAL          : Court rulings, lawsuits, constitutionality, judicial review, jurisdiction, or statutory procedure.
  6  POLICY         : Government legislation, bans, regulations, public programs, or institutional/administrative action.
  7  CRIME          : Criminal offenses, shootings, arrests, law enforcement, prisons, sentencing, or executions.
  8  SECURITY       : National security, terrorism, military/defense, public safety threats, or border/homeland security.
  9  HEALTH         : Disease, addiction (e.g., smoking/drugs), medical care, mental health, public health, or mortality risk.
  10 QOL            : Everyday quality of life, living standards, housing, schools/education, or local community wellbeing.
  11 CULTURAL_ID    : Ethnic, racial, national, or linguistic heritage, demographic identity, and cultural assimilation.
  12 PUBLIC_OPINION : Polls, surveys, protests, marches, voter backlash, or public approval/sentiment.
  13 POLITICAL      : Electoral dynamics, party politics, campaigns, partisan clashes, or political power struggles.
  14 OTHER          : International diplomacy, foreign treaties/reputation, or headlines not fitting categories 1-13.

HEADLINES TO ANALYZE:
{items}
"""

STANCE_PROMPT = """
You are an expert in open-target stance detection for news headlines. For each numbered headline, identify the single main target (subject, policy, actor, or proposal) and determine the stance expressed toward that target.

CRITICAL RULES:
- Output JSON with key "analyses" containing one object per input headline in exact order, matching "id".
- Base your judgment strictly on the headline text — do not infer editorial ideology from external knowledge.
- Separate tone from stance: dramatic or urgent wording about an event ("Fierce clash erupts over border bill") does NOT imply FAVOR or AGAINST if the headline does not take a side on the target itself -> classify as NEUTRAL.
- Attribution rule:
  - Set "attributed": true ONLY when "stance" is FAVOR or AGAINST AND that stance is explicitly attributed to a cited/quoted third-party source, critic, official, or speaker (e.g., "X says...", "Critics slam...", "'Terrible': Y attacks...").
  - Set "attributed": false when the headline asserts FAVOR/AGAINST directly in its own voice without attribution, OR whenever "stance" is NEUTRAL.

STANCE  ->  "stance": {{ "target": "...", "stance": StanceName, "attributed": true/false }}
  - target     : Concise noun phrase (1-5 words) naming the primary subject, policy, entity, or action evaluated.
  - stance     :
      FAVOR   = Supports, praises, endorses, defends, or frames the target positively.
      AGAINST = Opposes, criticizes, attacks, warns against, or frames the target negatively.
      NEUTRAL = Straight factual reporting, balanced coverage, or genuine open question with no clear leaning.
  - attributed : Boolean (true if FAVOR/AGAINST is reported from a cited speaker/group; false otherwise).

CONTRASTIVE EXAMPLES:
- "Senate passes border bill in 54-46 vote" -> target: "border bill", stance: "NEUTRAL", attributed: false
- "Why the carbon tax fails working families" -> target: "carbon tax", stance: "AGAINST", attributed: false
- "New transit plan promises faster, cleaner commutes" -> target: "new transit plan", stance: "FAVOR", attributed: false
- "Trump's rhetoric inappropriate for a US president, Albanese says" -> target: "Trump's rhetoric", stance: "AGAINST", attributed: true
- "Fierce clash erupts in Congress over healthcare subsidy" -> target: "healthcare subsidy", stance: "NEUTRAL", attributed: false

HEADLINES TO ANALYZE:
{items}
"""

MACRO_TASK_SPECS: Dict[str, Dict[str, Any]] = {
    "BIAS": {
        "prompt": BIAS_TONE_PROMPT,
        "fields": ("bias", "tone"),
    },
    "CHARACTER_ROLES": {
        "prompt": CHARACTER_ROLES_PROMPT,
        "fields": ("character_roles",),
    },
    "FRAMING": {
        "prompt": FRAMING_PROMPT,
        "fields": ("framing",),
    },
    "FOCUS": {
        "prompt": FOCUS_PROMPT,
        "fields": ("focus",),
    },
    "STANCE": {
        "prompt": STANCE_PROMPT,
        "fields": ("stance",),
    },
}

DEFAULT_ITEM_PAYLOAD: Dict[str, Any] = {
    "bias": [],
    "tone": 1,
    "character_roles": [],
    "framing": 6,
    "focus": [14],
    "stance": {"target": "", "stance": "NEUTRAL", "attributed": False},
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

        clean_name = task_name.title().replace("_", "")
        sub_item_cls = create_model(f"{clean_name}ItemModel", **field_defs)
        sub_resp_cls = create_model(
            f"{clean_name}BatchResponse",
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
            raise ValueError(
                f"Unknown macro-tasks: {unknown}. Valid tasks: {list(MACRO_TASK_SPECS.keys())}"
            )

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
