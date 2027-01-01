"""
Whisper Deterministic Disambiguator (WDD) — Bezkosztowe (0.00 PLN) Rozstrzyganie Niejednoznaczności Angielskiego Pivotu.
Automatycznie wydobywa twarde cechy z japońskiego audio seiyū (Whisper) i skryptu EN:
- K1: Płeć i bliskość adresata 2. osoby ('you')
- K2: Liczba gramatyczna adresata 2. osoby ('you' -> lp. vs lm.)
- K3: Płeć autoreferencyjna mówcy 1. osoby ('I / me / my')
- K4: Hierarchia pokrewieństwa i role społeczne (starszy/młodszy brat/siostra, szef yakuzy/armii)
- K5: Wektory przysługi i beneficjent działań (kureru vs ageru vs morau)
- K6: Odwrócona biegunowość pytań negatywnych (Echo Agreement: Hai/Un po pytaniu z przeczeniem -> 'Nie / Zgadza się')
- K7: Rejestr społeczny i dystans T-V (Keigo vs Kudaketa -> Pan/Pani vs per Ty)
- K8: Trójstopniowa deiksa przestrzenna (Ko-So-A-Do: kore vs sore vs are)

Moduł ten odciąża modele Gemini (AGENTS.md §0), eliminując wielolinijkowe mikro-zakazy w promptach
na rzecz ultrazwięzłej metadanej SSOT oraz zapewniając deterministyczny bezpiecznik w EpisodeQualityGate (0.00 PLN).
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any, List, Tuple, Set
import re


@dataclass
class DisambiguationTag:
    speaker_gender: Optional[str] = None       # "MALE" | "FEMALE"
    speaker_age_class: Optional[str] = None    # "CHILD_MALE" | "CHILD_FEMALE" | "ADULT_MALE" | "ADULT_FEMALE" | "ELDERLY_MALE" | "ELDERLY_FEMALE" | "UNKNOWN"
    addressee_gender: Optional[str] = None     # "MALE" | "FEMALE" | "MIXED"
    addressee_age_class: Optional[str] = None  # "CHILD" | "ADULT" | "ELDERLY"
    addressee_number: Optional[str] = None     # "SINGULAR" | "DUAL" | "PLURAL"
    social_register: Optional[str] = None      # "INFORMAL_TY" | "FORMAL_PAN"
    pragmatic_attitude: Optional[str] = None   # "HOSTILE" | None (Kisama / Temee)
    polar_response: Optional[str] = None       # "NEGATIVE_CONFIRM" (Hai/Un po pytaniu negatywnym -> 'Nie')
    kinship_role: Optional[str] = None         # "STARSZY_BRAT" | "MLODSZY_BRAT" | "STARSZA_SIOSTRA" | "MLODSZA_SIOSTRA" | "SZEF"
    benefactive: Optional[str] = None          # "FOR_ME" | "FOR_THEM"
    spatial_deictic: Optional[str] = None      # "to tutaj (blisko mówcy)" | "to tam (blisko rozmówcy)" | "tamto (daleko)"
    is_phantom_audio: bool = False             # no_speech_prob > 0.85
    low_acoustic_confidence: bool = False     # avg_logprob < -1.0
    is_hallucination_loop: bool = False       # compression_ratio > 2.4 or repetitive n-gram
    is_shock_drop: bool = False               # Filar CLXXVIII: sudden drop >= 12 dBFS / shout -> whisper
    detected_markers: Optional[List[str]] = None

    @property
    def kinship_term(self) -> Optional[str]:
        if not self.kinship_role:
            return None
        mapping = {
            "STARSZY_BRAT": "starszy brat",
            "STARSZY_BRAT_LUB_SZEF": "starszy brat",
            "MLODSZY_BRAT": "młodszy brat",
            "STARSZA_SIOSTRA": "starsza siostra",
            "MLODSZA_SIOSTRA": "młodsza siostra",
        }
        return mapping.get(self.kinship_role, self.kinship_role)

    @property
    def benefactive_direction(self) -> Optional[str]:
        if self.benefactive == "FOR_ME":
            return "dla mnie / mnie"
        elif self.benefactive == "FOR_THEM":
            return "dla niego / kogoś"
        return self.benefactive

    @property
    def polar_agreement(self) -> bool:
        return self.polar_response == "NEGATIVE_CONFIRM"

    @property
    def honorific_register(self) -> Optional[str]:
        if self.social_register == "FORMAL_PAN":
            return "Pan/Pani/Uprzejmy"
        elif self.social_register == "INFORMAL_TY":
            return "Ty/Swobodny"
        return self.social_register

    @property
    def addressee_is_group(self) -> bool:
        return self.addressee_number in ("PLURAL", "DUAL")

    @property
    def addressee_register(self) -> Optional[str]:
        return self.social_register

    @addressee_register.setter
    def addressee_register(self, value: Optional[str]):
        self.social_register = value

    def is_empty(self) -> bool:
        return not any([
            self.speaker_gender, self.addressee_gender, self.addressee_number,
            self.social_register, getattr(self, "pragmatic_attitude", None),
            self.polar_response, self.kinship_role,
            self.benefactive, self.spatial_deictic, self.is_shock_drop
        ])


class WhisperDisambiguator:
    """
    Wysokowydajny silnik analizy leksykalno-akustycznej Whisper (0.00 PLN).
    Mapuje wykładniki języka japońskiego na jednoznaczne dyskryminatory fleksyjno-semantyczne.
    """

    # --- Kanji Pronoun Anchors chroniące przed sufiksem -kun i złożeniami jukugo (Dyrektywy 4 i 5) ---
    KANJI_PRONOUN_PATTERNS = {
        "私": r"私(?=[はがのもにをと、,\s]|$)",
        "君": r"(?<![\u4e00-\u9fff\u3040-\u30ff])君(?=[はがのもにをと、,\s]|$)",
        "手前": r"手前(?=[はがも！!…\s、,]|$)",
        "皆": r"皆(?!無|既|殺)",
        "うち": r"うち(?=[はがもをだっ、。！？])",
        "uchi": r"(?<![A-Za-z])uchi\s+(?:wa|ga|mo|o|wo|da|tte)\b",
    }

    _SELF_ID_YOUNG_BOY_EN_RE = re.compile(
        r"\b(?:i\s+am|i['’]m)\s+(?:just\s+|only\s+|still\s+|a\s+|an\s+|the\s+|your\s+)*"
        r"(?:boy|lad|kiddo|son|little\s+guy|young\s+master|schoolboy|young\s+man)\b",
        re.IGNORECASE,
    )
    _SELF_ID_YOUNG_GIRL_EN_RE = re.compile(
        r"\b(?:i\s+am|i['’]m)\s+(?:just\s+|only\s+|still\s+|a\s+|an\s+|the\s+|your\s+)*"
        r"(?:little\s+girl|girl|lass|missy|young\s+lady|daughter|little\s+lady|schoolgirl)\b",
        re.IGNORECASE,
    )
    _FEMALE_IMPERATIVE_RE = re.compile(
        r"(?:(?:nasai|choudai)(?=$|[\s.,!?…\]\)~])|(?:なさい|ちょうだい)(?=$|[\s.,。、!?！？…」』\)\]~〜]))",
        re.IGNORECASE,
    )
    _MALE_IMPERATIVE_RE = re.compile(
        r"(?:\b(?:tamae|kure|shiro|koi|koiyo|miro|yare)\b(?=\s*(?:[!?.…,\]]|$))|"
        r"(?:たまえ|くれ|(?<!う)しろ|来い|見ろ|やれ)(?=\s*(?:[!！?？.。、…‥,\]]|$)))",
        re.IGNORECASE,
    )
    _FEMALE_CHAN_VOC_RE = re.compile(r"(?:(?:^|[\s\-])chan\b|ちゃん|チャン)", re.IGNORECASE)
    _MALE_KUN_VOC_RE = re.compile(r"(?:(?:^|[\s\-])kun\b|くん|クン|[\u4e00-\u9fff\u3040-\u30ff]君(?=$|[\s.,。、!?！？…]))", re.IGNORECASE)

    @classmethod
    def _match_jp_token(cls, m: str, text: str) -> bool:
        if m in cls.KANJI_PRONOUN_PATTERNS:
            return bool(re.search(cls.KANJI_PRONOUN_PATTERNS[m], text))
        if any('\u3040' <= c <= '\u309f' or '\u30a0' <= c <= '\u30ff' or '\u4e00' <= c <= '\u9fff' for c in m):
            return m in text
        return bool(re.search(rf"\b{re.escape(m)}\b", text))

    # --- K1: Zaimki 2. osoby (Adresat) ---
    HOSTILE_2ND_PERSON = ["temee", "手前", "てめえ", "テメエ", "kisama", "貴様", "きさま", "キサマ"]
    MASC_INFORMAL_2ND_PERSON = [
        "omae", "お前", "おまえ", "オマエ", "temee", "手前", "てめえ", "テメエ", "kisama", "貴様", "きさま", "キサマ", "anta", "あんた", "アンタ"
    ]
    EQUAL_JUNIOR_2ND_PERSON = ["kimi", "君", "きみ", "キミ"]
    FEMALE_HONORIFIC_VOCATIVES = ["-chan", "chan", "ちゃん", "チャン"]
    MALE_HONORIFIC_VOCATIVES = ["-kun", "kun", "君", "くん", "クン"]

    # --- K2: Liczba mnoga i podwójna adresata (Plural & Dual markers) ---
    DUAL_MARKERS = [
        "futari", "ふたり", "二人", "futari-tomo", "二人とも",
        "ofutari", "futari tomo", "お二人", "おふたり", "ふたりとも",
        "ryouhou", "両方", "docchi", "どっち"
    ]
    THIRD_PERSON_PLURAL_MARKERS = [
        "koitsura", "aitsura", "soitsura", "karera", "kanojora",
        "こいつら", "あいつら", "そいつら", "彼ら", "彼女ら",
    ]
    PLURAL_MARKERS = [
        "omae-tachi", "omaetachi", "お前たち", "お前達",
        "omae-ra", "omaera", "お前ら",
        "kisama-tachi", "kisamatachi", "貴様たち", "貴様達",
        "kisama-ra", "kisamara", "貴様ら",
        "temee-ra", "temeera", "てめえら", "テメエら",
        "anta-tachi", "antatachi", "あんたたち", "あんたら",
        "kimi-tachi", "kimitachi", "君たち", "君達",
        "anata-tachi", "anatatachi", "あなたたち", "あなた達",
        "minna", "みんな", "皆", "mina-san", "minasan", "皆さん",
        "mina-sama", "minasama", "皆様", "shokun", "諸君", "zen'in", "全員",
    ]
    # Standard 16.1c: Ambiguous 3P/2P collective markers require context check (not blind 2P PLURAL)
    _AMBIGUOUS_COLLECTIVE_JP_MARKERS = {"minna", "みんな", "皆", "zen'in", "全員"}
    HARD_2P_PLURAL_MARKERS = (
        lambda _pl, _amb: [m for m in _pl if m not in _amb]
    )(PLURAL_MARKERS, _AMBIGUOUS_COLLECTIVE_JP_MARKERS)
    _JP_3P_COLLECTIVE_CTX_RE = re.compile(
        r"(?:のみんな|の皆|全員の|人全員|の全員"
        r"|(?:みんな|皆|全員)(?:を|に|の|が|は|勘違い|引き返)"
        r"|\bno\s+minna\b|\bzen'in\s+no\b|\b(?:minna|zen'in)\s+(?:wo|o|ni|no|ga|wa)\b)",
        re.IGNORECASE,
    )
    _EN_3P_COLLECTIVE_REF_RE = re.compile(
        r"\b(?:everyone|everybody|villagers|people|they|them|their|all\s+the\s+\w+)\b",
        re.IGNORECASE,
    )
    _EN_EXPLICIT_GROUP_VOC_RE = re.compile(
        r"(?:^[\s\"'„«–—\-]*(?:everyone|everybody|all\s+of\s+you|you\s+guys|guys)\s*[,!?…]"
        r"|,\s*(?:everyone|everybody|all\s+of\s+you|guys)\s*[.!?…\"'”»]*$)",
        re.IGNORECASE,
    )

    # --- K3: Zaimki 1. osoby (Mówca), Cząstki płciowe & Rodzajowe imperatywy ---
    FEMALE_IMPERATIVES = [
        "nasai", "なさい", "choudai", "ちょうだい"
    ]
    MALE_IMPERATIVES = [
        "tamae", "たまえ", "kure", "くれ", "shiro", "しろ", "koi", "来い", "koiyo", "miro", "見ろ", "yare", "やれ"
    ]
    YOUNG_BOY_JP_MARKERS = [
        "boku", "僕", "oira", "おいら", "bozu", "坊主", "bocchan", "坊ちゃん",
        "kozo", "小僧", "shounen", "少年", "otouto", "弟", "musuko", "息子"
    ]
    YOUNG_BOY_EN_MARKERS = [
        "boy", "lad", "kiddo", "son", "brother", "little guy", "young master",
        "schoolboy", "young man"
    ]
    YOUNG_GIRL_JP_MARKERS = [
        "ojousan", "ojou-san", "ojou-chan", "jou-chan", "onnanoko", "shoujo", "musume", "imouto",
        "女の子", "少女", "嬢ちゃん", "お嬢さん", "お嬢ちゃん", "妹", "娘"
    ]
    YOUNG_GIRL_EN_MARKERS = [
        "little girl", "girl", "lass", "missy", "young lady", "daughter", "little lady",
        "schoolgirl"
    ]
    MALE_1ST_PERSON = [
        "ore", "俺", "おれ", "オレ", "boku", "僕", "ぼく", "ボク", "oira", "おいら", "オイラ", "washi", "わし",
        "sessha", "拙者", "ware", "我", "wagahai", "吾輩"
    ]
    FEMALE_1ST_PERSON = [
        "atashi", "あたし", "アタシ", "atai", "あたい", "アタイ", "atakushi",
        "warawa", "妾", "uchi", "うち"
    ]
    FEMALE_SENTENCE_PARTICLES = [
        "kashira", "かしら", "wa yo", "わよ", "none", "のね",
        "no yo", "のよ", "te yo", "てよ", "wa", "わ"
    ]
    MALE_SENTENCE_PARTICLES = [
        "da zo", "だぞ", "da ze", "だぜ", "zo", "ぜ", "ぞ", "kai", "かい"
    ]

    # --- K4: Pokrewieństwo i hierarchia wieku ---
    OLDER_BROTHER_MARKERS = ["onii-san", "onii-chan", "nii-san", "nii-chan", "aniki", "aniue", "兄", "兄貴", "兄上"]
    YOUNGER_BROTHER_MARKERS = ["otouto", "弟"]
    OLDER_SISTER_MARKERS = ["onee-san", "onee-chan", "nee-san", "nee-chan", "aneue", "姉", "姉貴", "姉上"]
    YOUNGER_SISTER_MARKERS = ["imouto", "妹"]
    FATHER_MARKERS = ["otou-san", "tou-san", "chichi", "chichioya", "oyaji", "chichiue", "父", "父親", "親父", "父上", "お父さん"]
    MOTHER_MARKERS = ["okaa-san", "kaa-san", "haha", "hahaoya", "ofukuro", "hahaue", "母", "母親", "お袋", "母上", "お母さん"]
    GRANDFATHER_MARKERS = ["ojii-san", "jii-san", "jiji", "sofu", "祖父", "おじいさん", "爺", "じいさん"]
    GRANDMOTHER_MARKERS = ["obaa-san", "baa-san", "baba", "sobo", "祖母", "おばあさん", "婆", "ばあさん"]
    UNCLE_MARKERS = ["oji-san", "ojisan", "叔父", "伯父", "おじさん"]
    AUNT_MARKERS = ["oba-san", "obasan", "叔母", "伯母", "おばさん"]

    # --- K5: Wektory przysługi (Benefactives) ---
    BENEFACTIVE_FOR_ME = ["kureru", "kureta", "kure", "kudasaru", "kudasatta", "kudasai", "くれる", "くれた", "くださる", "ください"]
    BENEFACTIVE_FOR_THEM = ["ageru", "ageta", "yaru", "yatta", "あげる", "あげた", "やる", "やった"]

    # --- K6: Odpowiedzi na pytania negatywne ---
    AFFIRMATIVE_JP_TOKENS = ["hai", "はい", "ee", "ええ", "un", "うん", "sou da", "そうだ", "sou desu", "そうです"]

    # --- K7: Rejestr społeczny T-V ---
    KEIGO_FORMAL_MARKERS = [
        "desu", "masu", "mashita", "masen", "gozaimasu", "gozaimashita",
        "irasshai", "zonjimasu", "itashimasu", "o-kudasai", "kudasaimase",
        "です", "ます", "ました", "ません", "ございます", "いらっしゃる", "存じます"
    ]
    KUDAKETA_INFORMAL_MARKERS = [
        "da yo", "da na", "daro", "darou", "kure", "shiro", "koiyo", "janai",
        "だよ", "だな", "だろう", "くれ", "しろ", "じゃない"
    ]

    # --- K8: Deiksa przestrzenna ---
    DEICTIC_KO = ["kore", "kono", "koko", "kotchi", "これ", "この", "ここ", "こっち"]
    DEICTIC_SO = ["sore", "sono", "soko", "sotchi", "それ", "その", "そこ", "そっち"]
    DEICTIC_A = ["are", "ano", "asoko", "atchi", "あれ", "あの", "あそこ", "あっち"]

    @classmethod
    def _match_sentence_final_particle(cls, particle: str, jp_lower: str) -> bool:
        """
        Matches sentence-final feminine/masculine particles strictly at clause or
        sentence boundaries so mid-word substrings (e.g. 'のよ' in 'のように',
        'こと' in 'のことを', 'わ' in 'わかる', 'wa' in 'watashi', 'kai' in 'sekai')
        never emit false positive gender signals.
        """
        if not particle or not jp_lower:
            return False
        has_cjk = any(
            '\u3040' <= c <= '\u309f' or '\u30a0' <= c <= '\u30ff' or '\u4e00' <= c <= '\u9fff'
            for c in particle
        )
        esc = re.escape(particle)
        if has_cjk:
            return bool(re.search(rf"{esc}(?=$|[\s.,。、！？!?…」』\)\]~〜])", jp_lower))
        return bool(
            re.search(
                rf"(?:^|[\s,、。!?！？]){esc}(?=$|[\s.,、。!?！？…」』\)\]~〜])",
                jp_lower,
            )
        )

    @classmethod
    def disambiguate_line(
        cls,
        whisper_text: str = "",
        source_en: str = "",
        prev_whisper_text: str = "",
        prev_source_en: str = "",
        prev_pl: str = "",
        time_gap_ms: int = 0,
        is_sign: bool = False,
        clean_en: str = "",
        jp_audio: str = "",
        speaker: str = "",
        character_registry: Optional[Dict[str, str]] = None,
        series_bible: Optional[Any] = None,
        prev_clean_en: str = "",
        prev_clean_pl: str = "",
        **kwargs
    ) -> DisambiguationTag:
        """
        Główna metoda deterministycznego rozstrzygania cech wypowiedzi (0.00 PLN).
        """
        whisper_text = whisper_text or jp_audio or kwargs.get("jp_text", "") or kwargs.get("jp", "") or ""
        source_en = source_en or clean_en or kwargs.get("en_text", "") or kwargs.get("en", "") or ""
        prev_source_en = prev_source_en or prev_clean_en or kwargs.get("prev_en", "") or ""
        prev_pl = prev_pl or prev_clean_pl or kwargs.get("prev_pl", "") or ""

        tag = DisambiguationTag(detected_markers=[])
        if is_sign or (not whisper_text and not source_en):
            return tag

        jp_lower = whisper_text.lower()
        en_lower = (source_en or "").lower()
        prev_en_lower = (prev_source_en or "").lower()
        prev_jp_lower = (prev_whisper_text or "").lower()

        # -------------------------------------------------------------
        # K3: Płeć autoreferencyjna mówcy 1. osoby (I / me / my)
        # K3: Płeć autoreferencyjna mówcy 1. osoby ('I / me / my')
        # -------------------------------------------------------------
        has_male_1st = any(cls._match_jp_token(m, jp_lower) for m in cls.MALE_1ST_PERSON)
        has_female_1st = any(cls._match_jp_token(m, jp_lower) for m in cls.FEMALE_1ST_PERSON)
        has_female_particles = any(
            cls._match_sentence_final_particle(m, jp_lower)
            for m in cls.FEMALE_SENTENCE_PARTICLES
        )
        has_male_particles = any(
            cls._match_sentence_final_particle(m, jp_lower)
            for m in cls.MALE_SENTENCE_PARTICLES
        )

        has_young_boy_jp = any(
            cls._match_jp_token(m, jp_lower)
            for m in ("boku", "僕", "ぼく", "ボク", "oira", "おいら", "オイラ")
        )
        has_young_boy_en = bool(cls._SELF_ID_YOUNG_BOY_EN_RE.search(en_lower))
        has_young_girl_jp = False
        has_young_girl_en = bool(cls._SELF_ID_YOUNG_GIRL_EN_RE.search(en_lower))
        has_female_imperatives = bool(cls._FEMALE_IMPERATIVE_RE.search(jp_lower))
        has_male_imperatives = bool(cls._MALE_IMPERATIVE_RE.search(jp_lower))

        spk_is_boy_role = False
        spk_is_girl_role = False
        spk_is_elderly_female = False
        spk_is_elderly_male = False
        if speaker and (character_registry or series_bible):
            clean_spk = re.sub(r"\s*\(.*?\)", "", speaker).strip().lower()
            spk_desc = ""
            if character_registry:
                c_val = character_registry.get(clean_spk)
                if c_val is None:
                    for rk, rv in character_registry.items():
                        if re.sub(r"\s*\(.*?\)", "", str(rk)).strip().lower() == clean_spk:
                            c_val = rv
                            break
                if c_val is not None:
                    spk_desc = (c_val.get("description", "") if isinstance(c_val, dict) else str(c_val)).lower()
            if not spk_desc and series_bible and hasattr(series_bible, "data") and "characters" in series_bible.data:
                sb_chars = series_bible.data["characters"]
                b_val = sb_chars.get(clean_spk)
                if b_val is None:
                    for bk, bv in sb_chars.items():
                        if re.sub(r"\s*\(.*?\)", "", str(bk)).strip().lower() == clean_spk:
                            b_val = bv
                            break
                if b_val is not None:
                    spk_desc = (b_val.get("description", "") if isinstance(b_val, dict) else str(b_val)).lower()
            if any(k in spk_desc for k in ["chłopiec", "chłopak", "boy", "syn", "młodzieniec", "książę", "dziecko płci męskiej", "uczeń", "schoolboy", "lad"]):
                spk_is_boy_role = True
            if any(k in spk_desc for k in ["dziewczynka", "girl", "córka", "panienka", "mała dziewczynka", "uczennica", "schoolgirl", "lass"]):
                spk_is_girl_role = True
            if any(k in spk_desc for k in ["staruszka", "babcia", "stara kobieta", "elderly female", "grandmother", "old woman"]):
                spk_is_elderly_female = True
            if any(k in spk_desc for k in ["starzec", "dziadek", "stary mężczyzna", "elderly male", "grandfather", "old man"]):
                spk_is_elderly_male = True

        if has_young_boy_jp or has_young_boy_en or spk_is_boy_role:
            tag.speaker_gender = "MALE"
            tag.speaker_age_class = "CHILD_MALE"
            tag.detected_markers.append("K3:Chłopiec_M (Seiyū)")
        elif has_young_girl_jp or has_young_girl_en or spk_is_girl_role:
            tag.speaker_gender = "FEMALE"
            tag.speaker_age_class = "CHILD_FEMALE"
            tag.detected_markers.append("K3:Dziewczynka_K (Seiyū)")
        elif spk_is_elderly_female:
            tag.speaker_gender = "FEMALE"
            tag.speaker_age_class = "ELDERLY_FEMALE"
            tag.detected_markers.append("K3:Seniorka_K")
        elif spk_is_elderly_male:
            tag.speaker_gender = "MALE"
            tag.speaker_age_class = "ELDERLY_MALE"
            tag.detected_markers.append("K3:Senior_M")
        elif has_male_1st or (has_male_particles and not has_female_1st):
            tag.speaker_gender = "MALE"
            tag.speaker_age_class = "ADULT_MALE"
            tag.detected_markers.append("K3:Mówca_M")
        elif has_female_1st or has_female_particles:
            tag.speaker_gender = "FEMALE"
            tag.speaker_age_class = "ADULT_FEMALE"
            tag.detected_markers.append("K3:Mówca_K")
        elif has_female_imperatives and not has_male_1st:
            tag.speaker_gender = "FEMALE"
            tag.speaker_age_class = "ADULT_FEMALE"
            tag.detected_markers.append("K3:Mówca_K (Imperatyw)")
        elif has_male_imperatives and not has_female_1st:
            tag.speaker_gender = "MALE"
            tag.speaker_age_class = "ADULT_MALE"
            tag.detected_markers.append("K3:Mówca_M (Imperatyw)")

        # -------------------------------------------------------------
        # K2: Liczba gramatyczna adresata 2. osoby ('you' -> lp. vs lm. vs dual)
        # -------------------------------------------------------------
        has_dual_jp = any(cls._match_jp_token(m, jp_lower) for m in cls.DUAL_MARKERS)
        has_dual_en = bool(re.search(r"\b(?:both\s+of\s+you|you\s+two|two\s+of\s+you|the\s+two\s+of\s+you)\b", en_lower))
        has_hard_jp_plural = any(cls._match_jp_token(m, jp_lower) for m in cls.HARD_2P_PLURAL_MARKERS)
        has_ambiguous_jp_collective = any(
            cls._match_jp_token(m, jp_lower) for m in cls._AMBIGUOUS_COLLECTIVE_JP_MARKERS
        )
        has_explicit_en_group_voc = bool(cls._EN_EXPLICIT_GROUP_VOC_RE.search(en_lower))
        has_ambiguous_jp_2p_plural = False
        if has_ambiguous_jp_collective:
            if has_explicit_en_group_voc:
                has_ambiguous_jp_2p_plural = True
            else:
                jp_is_3p_ctx = bool(cls._JP_3P_COLLECTIVE_CTX_RE.search(jp_lower))
                en_has_3p_ref = bool(cls._EN_3P_COLLECTIVE_REF_RE.search(en_lower))
                if not jp_is_3p_ctx and not en_has_3p_ref:
                    has_ambiguous_jp_2p_plural = True
        has_jp_plural = has_hard_jp_plural or has_ambiguous_jp_2p_plural
        has_collective_vocative = bool(re.search(
            r"^(?:everyone|everybody|guys|team|class|all of you|ladies and gentlemen|people|soldiers|warriors|troops|men|you guys|you all(?!\s+right\b))[,!\?]|"
            r"\b(?:you\s+guys|you\s+all(?!\s+right\b)|your\s+futures)\b|"
            r"\b(?:attention everyone|listen up,?\s*(?:everyone|guys|team|all of you|soldiers|men)?)\b|"
            r"\b(?:to all of you|for all of you)\b",
            en_lower
        ))

        # Adresatywne znaczniki tytularne i wiekowe
        has_chan = bool(cls._FEMALE_CHAN_VOC_RE.search(jp_lower))
        has_kun = bool(cls._MALE_KUN_VOC_RE.search(jp_lower))
        has_boy_addr_jp = any(cls._match_jp_token(m, jp_lower) for m in ["bocchan", "坊ちゃん", "bozu", "坊主", "kozo", "小僧", "shounen", "少年", "otouto", "弟"])
        has_boy_addr_en = any(re.search(rf"\b{re.escape(m)}\b", en_lower) for m in ["boy", "lad", "kiddo", "son", "young master"])
        has_girl_addr_jp = any(cls._match_jp_token(m, jp_lower) for m in cls.YOUNG_GIRL_JP_MARKERS)
        has_girl_addr_en = any(re.search(rf"\b{re.escape(m)}\b", en_lower) for m in cls.YOUNG_GIRL_EN_MARKERS)

        if has_dual_jp or has_dual_en:
            tag.addressee_number = "DUAL"
            tag.detected_markers.append("K2:Adresat_DUAL")
        elif has_jp_plural or has_collective_vocative:
            tag.addressee_number = "PLURAL"
            tag.detected_markers.append("K2:Adresat_LM")
        else:
            # Doktryna Twardych Dowodów (Epistemic Proof Chain):
            # Liczbę pojedynczą adresata przypisujemy wyłącznie przy twardym dowodzie obecności zaimka 2. os.,
            # wołacza lub tytulatury adresatywnej. W przeciwnym razie liczba adresata pozostaje None (Zero-Evidence Invariance Gate).
            has_2nd_person = any(cls._match_jp_token(m, jp_lower) for m in cls.MASC_INFORMAL_2ND_PERSON + cls.EQUAL_JUNIOR_2ND_PERSON + ["anata", "あなた"]) or bool(re.search(r"\b(?:you|your|yours|yourself)\b", en_lower))
            if has_2nd_person or has_boy_addr_jp or has_boy_addr_en or has_girl_addr_jp or has_girl_addr_en or has_chan or has_kun:
                tag.addressee_number = "SINGULAR"
            else:
                tag.addressee_number = None

        # -------------------------------------------------------------
        # K1: Płeć i wiek adresata 2. osoby ('you') - Twarde Dowody Onomastyczne i Tytularne
        # -------------------------------------------------------------

        if tag.addressee_number == "SINGULAR":
            if has_girl_addr_jp or has_girl_addr_en:
                tag.addressee_gender = "FEMALE"
                tag.addressee_age_class = "CHILD"
                tag.detected_markers.append("K1:Adresat_K (Dziewczynka)")
            elif has_boy_addr_jp or has_boy_addr_en:
                tag.addressee_gender = "MALE"
                tag.addressee_age_class = "CHILD"
                tag.detected_markers.append("K1:Adresat_M (Chłopiec)")
            elif has_chan:
                tag.addressee_gender = "FEMALE"
                tag.addressee_age_class = "ADULT"
                tag.detected_markers.append("K1:Adresat_K (-chan)")
            elif has_kun:
                tag.addressee_gender = "MALE"
                tag.addressee_age_class = "ADULT"
                tag.detected_markers.append("K1:Adresat_M (-kun)")
            # Zaimki omae, anta, temee, kisama celowo NIE definiują płci (przeniesione do K7 jako rejestr nieformalny)
        elif tag.addressee_number == "DUAL":
            if has_chan or any(w in en_lower for w in ["girls", "ladies", "women"]):
                tag.addressee_gender = "FEMALE"
            elif has_kun or any(w in en_lower for w in ["boys", "men"]):
                tag.addressee_gender = "MALE"
            else:
                tag.addressee_gender = "MIXED"
        elif tag.addressee_number == "PLURAL":
            if has_chan or any(w in en_lower for w in ["girls", "ladies", "women", "dziewczęta", "kobiety"]):
                tag.addressee_gender = "FEMALE"

        # -------------------------------------------------------------
        # K4: Hierarchia pokrewieństwa i role społeczne
        # -------------------------------------------------------------
        has_older_bro = any(m in jp_lower for m in cls.OLDER_BROTHER_MARKERS)
        has_younger_bro = any(m in jp_lower for m in cls.YOUNGER_BROTHER_MARKERS)
        has_older_sis = any(m in jp_lower for m in cls.OLDER_SISTER_MARKERS)
        has_younger_sis = any(m in jp_lower for m in cls.YOUNGER_SISTER_MARKERS)
        has_father = any(m in jp_lower for m in cls.FATHER_MARKERS)
        has_mother = any(m in jp_lower for m in cls.MOTHER_MARKERS)
        has_grandfather = any(m in jp_lower for m in cls.GRANDFATHER_MARKERS)
        has_grandmother = any(m in jp_lower for m in cls.GRANDMOTHER_MARKERS)
        has_uncle = any(m in jp_lower for m in cls.UNCLE_MARKERS)
        has_aunt = any(m in jp_lower for m in cls.AUNT_MARKERS)

        if "aniki" in jp_lower or "兄貴" in jp_lower:
            # Sprawdź czy to relacja podwładny-szef czy rodzina
            if any(w in en_lower for w in ["boss", "bro", "brother", "big bro", "chief"]):
                tag.kinship_role = "STARSZY_BRAT_LUB_SZEF"
                tag.detected_markers.append("K4:Aniki")
        elif has_older_bro:
            tag.kinship_role = "STARSZY_BRAT"
            tag.detected_markers.append("K4:StarszyBrat")
        elif has_younger_bro:
            tag.kinship_role = "MLODSZY_BRAT"
            tag.detected_markers.append("K4:MłodszyBrat")
        elif has_older_sis:
            tag.kinship_role = "STARSZA_SIOSTRA"
            tag.detected_markers.append("K4:StarszaSiostra")
        elif has_younger_sis:
            tag.kinship_role = "MLODSZA_SIOSTRA"
            tag.detected_markers.append("K4:MłodszaSiostra")
        elif has_father:
            tag.kinship_role = "OJCIEC"
            tag.detected_markers.append("K4:Ojciec")
        elif has_mother:
            tag.kinship_role = "MATKA"
            tag.detected_markers.append("K4:Matka")
        elif has_grandfather:
            tag.kinship_role = "DZIADEK"
            tag.detected_markers.append("K4:Dziadek")
        elif has_grandmother:
            tag.kinship_role = "BABCIA"
            tag.detected_markers.append("K4:Babcia")
        elif has_uncle:
            tag.kinship_role = "WUJ"
            tag.detected_markers.append("K4:Wuj")
        elif has_aunt:
            tag.kinship_role = "CIOTKA"
            tag.detected_markers.append("K4:Ciotka")

        # -------------------------------------------------------------
        # K5: Wektory przysługi i kierunkowość działań
        # -------------------------------------------------------------
        has_kureru = any(m in jp_lower for m in cls.BENEFACTIVE_FOR_ME)
        has_ageru = any(m in jp_lower for m in cls.BENEFACTIVE_FOR_THEM)
        if has_kureru and not has_ageru:
            tag.benefactive = "FOR_ME"
            tag.detected_markers.append("K5:DlaMnie (kureru)")
        elif has_ageru and not has_kureru:
            tag.benefactive = "FOR_THEM"
            tag.detected_markers.append("K5:DlaCiebie (ageru)")

        # -------------------------------------------------------------
        # K6: Odwrócona biegunowość pytań negatywnych (Echo Agreement)
        # -------------------------------------------------------------
        is_prev_neg_q = (prev_en_lower.endswith("?") or prev_jp_lower.endswith("?") or "？" in prev_jp_lower) and (
            any(re.search(rf"\b{re.escape(w)}\b", prev_en_lower) for w in [
                "not", "don't", "aren't", "didn't", "can't", "won't", "haven't", "isn't", "couldn't", "shouldn't", "never"
            ]) or any(m in prev_jp_lower for m in [
                "nai", "ない", "masen", "ません", "nakatta", "なかった", "janai", "じゃない"
            ]) or bool(re.search(r"\bnie\s+[a-ząćęłńóśźż]+", prev_pl, re.IGNORECASE))
        )
        curr_is_affirmative_jp = any(cls._match_jp_token(t, jp_lower) for t in cls.AFFIRMATIVE_JP_TOKENS)

        if time_gap_ms < 6000 and is_prev_neg_q and curr_is_affirmative_jp:
            tag.polar_response = "NEGATIVE_CONFIRM"
            tag.detected_markers.append("K6:EchoAgreement (Hai -> Nie)")

        # -------------------------------------------------------------
        # K7: Rejestr społeczny T-V
        # -------------------------------------------------------------
        has_keigo = any(m in jp_lower for m in cls.KEIGO_FORMAL_MARKERS)
        has_hostile = any(cls._match_jp_token(m, jp_lower) for m in cls.HOSTILE_2ND_PERSON)
        has_2nd_informal = any(cls._match_jp_token(m, jp_lower) for m in cls.MASC_INFORMAL_2ND_PERSON + cls.EQUAL_JUNIOR_2ND_PERSON)
        has_kudaketa = any(m in jp_lower for m in cls.KUDAKETA_INFORMAL_MARKERS) or has_2nd_informal or has_hostile

        if has_hostile:
            tag.pragmatic_attitude = "HOSTILE"
            tag.social_register = "INFORMAL_TY"
            tag.detected_markers.append("K7:Wrogi (Kisama/Temee)")
        elif has_keigo and not has_kudaketa:
            tag.social_register = "FORMAL_PAN"
            tag.detected_markers.append("K7:Formalny (Keigo)")
        elif has_kudaketa and not has_keigo:
            tag.social_register = "INFORMAL_TY"
            tag.detected_markers.append("K7:Nieformalny (Ty)")

        # -------------------------------------------------------------
        # K8: Deiksa przestrzenna (Ko-So-A-Do)
        # -------------------------------------------------------------
        if any(re.search(rf"\b{re.escape(m)}\b", jp_lower) for m in cls.DEICTIC_KO):
            tag.spatial_deictic = "to tutaj (blisko mówcy)"
        elif any(re.search(rf"\b{re.escape(m)}\b", jp_lower) for m in cls.DEICTIC_SO):
            tag.spatial_deictic = "to tam (blisko rozmówcy)"
        elif any(re.search(rf"\b{re.escape(m)}\b", jp_lower) for m in cls.DEICTIC_A):
            tag.spatial_deictic = "tamto (daleko od obu)"

        return tag

    @classmethod
    def format_compact_ssot_tag(cls, tag: DisambiguationTag) -> str:
        """
        Formatuje maksymalnie zwięzłą, jednolinijkową metadaną SSOT do promptu Fazy 2.
        Zero zbędnego szumu, zero wielolinijkowych mikro-nakazów (zgodnie z AGENTS.md §0).
        """
        if not tag or tag.is_empty():
            return ""

        parts = []
        if tag.speaker_age_class == "CHILD_FEMALE":
            parts.append("Mówca: Mała Dziewczynka (Głos Seiyū / Formy Żeńskie: -łam / Prosty rejestr)")
        elif tag.speaker_age_class == "CHILD_MALE":
            parts.append("Mówca: Młody Chłopiec (Głos Seiyū / Formy Męskie: -łem)")
        elif tag.speaker_age_class == "ELDERLY_FEMALE":
            parts.append("Mówca: Starsza Kobieta (Głos Seiyū / Formy Żeńskie: -łam)")
        elif tag.speaker_age_class == "ELDERLY_MALE":
            parts.append("Mówca: Starszy Mężczyzna (Głos Seiyū / Formy Męskie: -łem)")
        elif tag.speaker_gender == "MALE":
            parts.append("Mówca: Męski (-łem)")
        elif tag.speaker_gender == "FEMALE":
            parts.append("Mówca: Żeński (-łam)")

        if tag.addressee_number == "SINGULAR":
            if tag.addressee_age_class == "CHILD":
                if tag.addressee_gender == "FEMALE":
                    parts.append("Odbiorca: Mała Dziewczynka (Rejestr: Ty, opiekuńczy)")
                else:
                    parts.append("Odbiorca: Mały Chłopiec (Rejestr: Ty, opiekuńczy)")
            elif tag.addressee_gender == "MALE":
                parts.append("Odbiorca: Mężczyzna (-łeś/ci)")
            elif tag.addressee_gender == "FEMALE":
                parts.append("Odbiorca: Kobieta (-łaś/ci)")
            else:
                parts.append("Odbiorca: 1 osoba (l. poj.: ci/tobie)")
        elif tag.addressee_number == "DUAL":
            if tag.addressee_gender == "FEMALE":
                parts.append("Odbiorca: Dwie Kobiety (L. podwójna: Obie / -łyście)")
            elif tag.addressee_gender == "MALE":
                parts.append("Odbiorca: Dwóch Mężczyzn (L. podwójna: Obaj / -liście)")
            else:
                parts.append("Odbiorca: Para Mieszana (L. podwójna: Oboje / -liście)")
        elif tag.addressee_number == "PLURAL":
            if tag.addressee_gender == "FEMALE":
                parts.append("Odbiorca: Grupa Kobiet (-łyście/wam)")
            else:
                parts.append("Odbiorca: Zbiorowość/Grupa (-liście/wam)")

        if tag.polar_response == "NEGATIVE_CONFIRM":
            parts.append("Odpowiedź na przeczenie: 'Nie' / 'Zgadza się'")

        if tag.kinship_role == "STARSZY_BRAT_LUB_SZEF":
            parts.append("Relacja: Aniki (Starszy brat lub szef)")
        elif tag.kinship_role == "STARSZY_BRAT":
            parts.append("Relacja: Starszy brat")
        elif tag.kinship_role == "MLODSZY_BRAT":
            parts.append("Relacja: Młodszy brat")
        elif tag.kinship_role == "STARSZA_SIOSTRA":
            parts.append("Relacja: Starsza siostra")
        elif tag.kinship_role == "MLODSZA_SIOSTRA":
            parts.append("Relacja: Młodsza siostra")
        elif tag.kinship_role == "WUJ":
            parts.append("Relacja: Wuj/starszy mężczyzna (MĘŻCZYZNA)")
        elif tag.kinship_role == "CIOTKA":
            parts.append("Relacja: Ciotka/starsza kobieta (KOBIETA)")

        if tag.benefactive == "FOR_ME":
            parts.append("Kierunek: Dla mnie (kureru)")
        elif tag.benefactive == "FOR_THEM":
            parts.append("Kierunek: Dla kogoś (ageru)")

        if getattr(tag, "pragmatic_attitude", None) == "HOSTILE":
            parts.append("Dystans: Skrajnie wrogi/Konfrontacyjny (Kisama/Temee)")
        elif tag.social_register == "FORMAL_PAN":
            parts.append("Dystans: Formalny (Pan/Pani)")
        elif tag.social_register == "INFORMAL_TY":
            parts.append("Dystans: Bezpośredni (Ty)")

        if tag.is_phantom_audio:
            parts.append("Dźwięk: Muzyka/Tło/Brak mowy")
        if tag.low_acoustic_confidence:
            parts.append("Akustyka: Niska pewność/Krzyk")
        if tag.is_hallucination_loop:
            parts.append("Filtr: Artefakt pętli zneutralizowany")
        if getattr(tag, "is_shock_drop", False):
            parts.append("Afekt: Załamanie/Szok (Ac=SHOCK_DROP)")

        if not parts:
            return ""

        return f" [AUDIO JP: {' | '.join(parts)}]"

    @classmethod
    def detect_hallucination_loop(
        cls,
        whisper_segment: Any,
        compression_ratio_threshold: float = 2.4,
        repetition_threshold: int = 4
    ) -> bool:
        """
        Detects Whisper repetition/hallucination loops (e.g. repeated tokens on long silence or background music).
        Returns True if the segment is a hallucinated loop and should be discarded.
        """
        if not whisper_segment:
            return False

        # 1. Check native compression_ratio if available from Whisper
        if isinstance(whisper_segment, dict):
            comp_ratio = whisper_segment.get("compression_ratio")
            if comp_ratio is not None and float(comp_ratio) > compression_ratio_threshold:
                return True
            text = str(whisper_segment.get("text", "")).strip()
        else:
            text = str(whisper_segment).strip()

        if not text:
            return False

        # 2. Check repetitive consecutive words or phrases
        words = text.split()
        if len(words) >= repetition_threshold:
            for i in range(len(words) - repetition_threshold + 1):
                window = words[i:i+repetition_threshold]
                if len(set(window)) == 1:
                    return True

        # 3. Check for repeated phrases in Japanese without spaces
        rep_patterns = [
            r"(.{2,10}?)\1{3,}",   # Same 2-10 char pattern repeated 4+ times
        ]
        for pat in rep_patterns:
            if re.search(pat, text):
                return True

        return False

    @classmethod
    def filter_voice_activity(
        cls,
        whisper_segment: Any,
        no_speech_threshold: float = 0.85
    ) -> bool:
        """
        Evaluates Voice Activity Detection (VAD) metadata from Whisper.
        Returns True if the segment is non-speech (music, noise, or silence).
        """
        if isinstance(whisper_segment, dict):
            no_speech = whisper_segment.get("no_speech_prob")
            if no_speech is not None and float(no_speech) >= no_speech_threshold:
                return True
        return False

    @classmethod
    def assess_acoustic_confidence(
        cls,
        whisper_segment: Any,
        low_confidence_threshold: float = -1.0
    ) -> str:
        """
        Assesses the acoustic confidence of the Whisper transcription based on avg_logprob.
        Returns: "HIGH", "NORMAL", or "LOW".
        """
        if isinstance(whisper_segment, dict):
            logprob = whisper_segment.get("avg_logprob")
            if logprob is not None:
                lp = float(logprob)
                if lp < low_confidence_threshold:
                    return "LOW"
                elif lp > -0.3:
                    return "HIGH"
        return "NORMAL"

    @classmethod
    def detect_batch_discourse_categories(cls, combined_en: str, combined_jp: str) -> Set[str]:
        """
        N-05: Ekstrahuje kategorie dyskursu z tekstu japońskiego (i mieszanego)
        dla modułu reguł dynamicznych rules.py bez naruszania Z1/Z4 w rules.py.
        Zwraca neutralne znaczniki kategorii:
        - "DIALECT_JP"
        - "ARCHAIC_JP"
        - "AGE_GENDER_JP"
        - "FEMALE_GROUP_JP"
        - "HONORIFIC_JP"
        - "AFFECT_JP"
        - "LYRICAL_HIGH_JP"
        - "LYRICAL_SUPPORT_JP"
        - "LYRICAL_JP"
        - "CULTURE_JP"
        - "AISATSU_JP"
        - "SEIYU_SOVEREIGNTY_JP"
        - "CODE_SWITCH_EN"
        """
        categories: Set[str] = set()
        en_lower = (combined_en or "").lower()
        jp_lower = (combined_jp or "").lower()
        full_text = f"{en_lower} {jp_lower}"

        # 1. DIALECT_JP (Dialekty, gwary, sociolekty, yakuwarigo)
        jp_dialect_pat = re.compile(
            r"\b(?:ya|yan|yade|yaro|nen|seya|akan|honma|dappe|dabe|washi|atai|wai|wagahai|jaken|koraa|suitoo|nankurunaisa|haisai|namara|shibareru|だべ|じゃけん|やん|やで|yaro|ねん|せや|あかん|ほんま|わし|あたい|わい|吾輩|desu\s*wa|masu\s*wa|desu\s*koto|arimasen\s*koto|masu\s*no\s*yo|naissu|ssu\s*kedo|ssu\s*ne|ssu\s*yo|ttanano|danano|kuretamae)\b",
            re.IGNORECASE
        )
        character_suffix_pat = re.compile(
            r"(?:^|[\s\-])(?:dechu|nyan|pyon|zura|gero|dabe)\b",
            re.IGNORECASE
        )
        jp_anchored_dialect_re = re.compile(
            r"(?:(?:いく|行(?:く)?|すっ|やる|だ)べ(?:[！？!?。、\s]|$)|(?:^|[、。\s])おら(?:は|が|の|に|を|も|たち|っち)|(?:てる|でる|はず|だけ|こと|いい|ない|な)ある(?:よ|ね|か|な)*(?:[！？!?。、\s]|$)|(?:いい|ない|な|何)やる(?:か|ね|よ)*(?:[！？!?。、\s]|$))"
        )
        jp_dialect_tokens = [
            "だべ", "じゃけん", "やん", "やで", "やろ", "ねん", "せや", "あかん", "ほんま",
            "わし", "あたい", "わい", "吾輩", "ですわ", "ますわ", "ですこと", "ありませんこと",
            "ますのよ", "ないっす", "っすけど", "っすね", "っすよ", "ったなの", "だなの", "くれたまえ"
        ]
        if (
            jp_dialect_pat.search(jp_lower)
            or jp_dialect_pat.search(en_lower)
            or any(tok in jp_lower for tok in jp_dialect_tokens)
            or character_suffix_pat.search(jp_lower)
            or character_suffix_pat.search(en_lower)
            or jp_anchored_dialect_re.search(jp_lower)
        ):
            categories.add("DIALECT_JP")

        # 2. ARCHAIC_JP (Archaizacja, etykieta dworska)
        jp_archaic_pat = re.compile(
            r"\b(?:sessha|ojou|chichi-ue|haha-ue|gozaimasu|de gozaru)\b",
            re.IGNORECASE
        )
        jp_archaic_tokens = ["拙者", "お嬢", "父上", "母上", "ござる", "ございます"]
        if (
            jp_archaic_pat.search(jp_lower)
            or jp_archaic_pat.search(en_lower)
            or any(tok in jp_lower for tok in jp_archaic_tokens)
        ):
            categories.add("ARCHAIC_JP")

        # 3. AGE_GENDER_JP & FEMALE_GROUP_JP
        jp_age_gender_pat = re.compile(
            r"\b(?:kanojo-tachi|kanojotachi|onnatachi|shonen|baba|bba)\b",
            re.IGNORECASE
        )
        jp_age_gender_tokens = ["彼女たち", "彼女達", "女たち", "女達", "少年", "ばばあ", "ババア"]
        if (
            jp_age_gender_pat.search(jp_lower)
            or jp_age_gender_pat.search(en_lower)
            or any(tok in jp_lower for tok in jp_age_gender_tokens)
        ):
            categories.add("AGE_GENDER_JP")
            if any(k in full_text for k in ["kanojo-tachi", "kanojotachi", "onnatachi", "彼女たち", "彼女達", "女たち", "女達"]):
                categories.add("FEMALE_GROUP_JP")

        # 4. HONORIFIC_JP (Tytulatura i honoryfikatory)
        jp_honorifics_pat = re.compile(
            r"(?:-san|-kun|-chan|-sama|-sensei|-dono|先生|先輩|様|殿|師匠)",
            re.IGNORECASE
        )
        if jp_honorifics_pat.search(jp_lower) or jp_honorifics_pat.search(en_lower):
            categories.add("HONORIFIC_JP")

        # 5. AFFECT_JP (Kakegoe, ekspresja afektywna)
        if "kakegoe" in full_text:
            categories.add("AFFECT_JP")

        # 6. LYRICAL_JP (Liryka emocjonalna, melancholia)
        dyn9_high_pat = re.compile(
            r"\b(?:namida|sayonara|sabishii|kanashii)\b",
            re.IGNORECASE
        )
        dyn9_support_pat = re.compile(
            r"\b(?:natsukashii|itoshii)\b",
            re.IGNORECASE
        )
        if dyn9_high_pat.search(full_text) or any(tok in jp_lower for tok in ["涙", "さようなら", "さよなら", "寂しい", "悲しい"]):
            categories.add("LYRICAL_HIGH_JP")
            categories.add("LYRICAL_JP")
        if dyn9_support_pat.search(full_text) or any(tok in jp_lower for tok in ["懐かしい", "愛しい"]):
            categories.add("LYRICAL_SUPPORT_JP")
            categories.add("LYRICAL_JP")

        # 7. CULTURE_JP (Realia kulturowe, humor, kalambury)
        jp_culture_pat = re.compile(
            r"\b(?:tsukkomi|boke|neta|gyagu|dajare|bento|onigiri|ramen|udon|soba|tempura|sushi|sake|mochi|takoyaki|okonomiyaki|kotatsu|yukata|kimono|giongo|gitaigo)\b",
            re.IGNORECASE
        )
        jp_culture_tokens = ["ツッコミ", "ボケ", "ネタ", "ギャグ", "駄洒落", "弁当", "おにぎり", "ラーメン", "うどん", "そば", "天ぷら", "寿司", "酒", "餅", "たこ焼き", "お好み焼き", "こたつ", "浴衣", "着物"]
        if jp_culture_pat.search(full_text) or any(tok in jp_lower for tok in jp_culture_tokens):
            categories.add("CULTURE_JP")

        # 8. AISATSU_JP
        if "tadaima" in full_text or "ただいま" in jp_lower:
            categories.add("AISATSU_JP")

        # 9. SEIYU_SOVEREIGNTY_JP
        jp_seiyu_pat = re.compile(
            r"\b(?:urusai|urusee|ussee|damare|tadaima)\b",
            re.IGNORECASE
        )
        jp_seiyu_tokens = ["うるさい", "うるせえ", "うっせえ", "黙れ", "ただいま"]
        if jp_seiyu_pat.search(full_text) or any(tok in jp_lower for tok in jp_seiyu_tokens):
            categories.add("SEIYU_SOVEREIGNTY_JP")

        # 10. CODE_SWITCH_EN (Code-switching JA+EN w dialogu japońskim)
        jp_codeswitch_pat = re.compile(
            r"(?:[ァ-ヶー]{4,}(?:します|した|して|する)|オーケーオッケ|オッケーオッケ|テンション上げ|\b(?:rifurekuto\s*shimasu|tenshon\s*age|ookee\s*okkee|ookeeokke)\b)",
            re.IGNORECASE
        )
        excluded_loanwords = ("クリア", "装備", "ガード", "チェック", "スタート", "セーブ", "ロード", "スキップ")
        if jp_codeswitch_pat.search(jp_lower) or jp_codeswitch_pat.search(en_lower):
            matched_str = ""
            m_jp = jp_codeswitch_pat.search(jp_lower)
            if m_jp:
                matched_str = m_jp.group(0)
            else:
                m_en = jp_codeswitch_pat.search(en_lower)
                if m_en:
                    matched_str = m_en.group(0)
            if not any(excl in matched_str for excl in excluded_loanwords):
                categories.add("CODE_SWITCH_EN")

        return categories

    @classmethod
    def validate_pragmatic_register_against_speaker(
        cls,
        register: Optional[str],
        speaker_name: str = "",
        character_dossier: Optional[Any] = None,
        character_registry_entry: Optional[Any] = None,
        audio_jp: str = "",
        clean_en: str = "",
        prosody_tags: str = "",
        setting_era: str = "",
        series_bible: Optional[Any] = None,
        **kwargs: Any
    ) -> Optional[str]:
        """
        Hotfix 11.1.5 (P1-1 / INC-AVT-026 / E-04):
        Weryfikuje zgodność wykrytego rejestru socjopragmatycznego z metadanymi mówcy.
        Działa deterministycznie w domenie pozytywnej (0.00 PLN).
        """
        if not register or not str(register).strip():
            return None

        reg_str = str(register).strip()
        reg_low = reg_str.lower()

        def _clean_actor_lookup(val: Optional[str]) -> str:
            s = str(val or "").strip()
            s = re.sub(r"\s*\([^)]*\)", "", s).strip()
            s = re.sub(r"[/\\](?:i|os|o)$", "", s, flags=re.IGNORECASE).strip()
            return re.sub(r"\s+", " ", s).strip()

        def _build_bible_alias_groups(bible: Any) -> Tuple[Dict[str, str], Dict[str, Set[str]]]:
            tok_to_canon: Dict[str, str] = {}
            canon_aliases: Dict[str, Set[str]] = {}
            if bible is None:
                return tok_to_canon, canon_aliases
            chars_src = None
            if hasattr(bible, "characters") and isinstance(bible.characters, dict):
                chars_src = bible.characters
            elif hasattr(bible, "data") and isinstance(bible.data, dict) and isinstance(bible.data.get("characters"), dict):
                chars_src = bible.data["characters"]
            if not chars_src:
                return tok_to_canon, canon_aliases
            ambig: Set[str] = set()
            for ck, cv in chars_src.items():
                if not ck or "->" in str(ck):
                    continue
                c_clean = _clean_actor_lookup(str(ck)).lower()
                if not c_clean:
                    continue
                al_set: Set[str] = {c_clean}
                if isinstance(cv, dict):
                    for al in (cv.get("aliases") or []):
                        al_c = _clean_actor_lookup(str(al)).lower()
                        if al_c:
                            al_set.add(al_c)
                canon_aliases[c_clean] = al_set
                for al_c in al_set:
                    prev = tok_to_canon.get(al_c)
                    if prev is not None and prev != c_clean:
                        ambig.add(al_c)
                    else:
                        tok_to_canon[al_c] = c_clean
            for a in ambig:
                tok_to_canon.pop(a, None)
            return tok_to_canon, canon_aliases

        def _dossier_field(obj: Any, key: str) -> str:
            if isinstance(obj, dict):
                return str(obj.get(key) or "")
            return str(getattr(obj, key, "") or "")

        spk_clean_lk = _clean_actor_lookup(speaker_name).lower()
        tok_to_canon, canon_aliases = _build_bible_alias_groups(series_bible)
        spk_alias_set: Set[str] = {spk_clean_lk} if spk_clean_lk else set()
        if speaker_name and str(speaker_name).strip():
            spk_alias_set.add(str(speaker_name).strip().lower())
        if spk_clean_lk in tok_to_canon:
            c_key = tok_to_canon[spk_clean_lk]
            spk_alias_set.update(canon_aliases.get(c_key, set()))

        dossiers = kwargs.get("character_dossiers")
        if not character_dossier and dossiers and isinstance(dossiers, list):
            # 1) Exact normalized match
            for d in dossiers:
                d_name_raw = _dossier_field(d, "name")
                d_clean = _clean_actor_lookup(d_name_raw).lower()
                if d_clean and spk_clean_lk and (d_clean == spk_clean_lk or d_name_raw.strip().lower() == str(speaker_name or "").strip().lower()):
                    character_dossier = d
                    break
            # 2) SeriesBible alias-set equivalence
            if not character_dossier and spk_alias_set:
                for d in dossiers:
                    d_clean = _clean_actor_lookup(_dossier_field(d, "name")).lower()
                    if not d_clean:
                        continue
                    d_aliases = {d_clean}
                    if d_clean in tok_to_canon:
                        d_aliases.update(canon_aliases.get(tok_to_canon[d_clean], set()))
                    if d_aliases & spk_alias_set:
                        character_dossier = d
                        break
            # 3) Unique full-name token match (no other dossier shares the token)
            if not character_dossier and spk_clean_lk and " " not in spk_clean_lk and len(spk_clean_lk) >= 2:
                token_hits = []
                for d in dossiers:
                    d_clean = _clean_actor_lookup(_dossier_field(d, "name")).lower()
                    d_tokens = [t for t in re.split(r"[\s_\-]+", d_clean) if t]
                    if spk_clean_lk in d_tokens:
                        token_hits.append(d)
                if len(token_hits) == 1:
                    character_dossier = token_hits[0]
            if not character_dossier and len(dossiers) == 1 and not spk_clean_lk:
                character_dossier = dossiers[0]

        reg_dict = kwargs.get("character_registry")
        if not character_registry_entry and reg_dict and isinstance(reg_dict, dict) and speaker_name:
            if speaker_name in reg_dict:
                character_registry_entry = reg_dict.get(speaker_name)
            else:
                for rk, rv in reg_dict.items():
                    if "->" in str(rk):
                        continue
                    rk_clean = _clean_actor_lookup(str(rk)).lower()
                    if rk_clean and rk_clean in spk_alias_set:
                        character_registry_entry = rv
                        break
                if not character_registry_entry and spk_clean_lk and " " not in spk_clean_lk and len(spk_clean_lk) >= 2:
                    rk_hits = []
                    for rk, rv in reg_dict.items():
                        if "->" in str(rk):
                            continue
                        rk_tokens = [t for t in re.split(r"[\s_\-]+", _clean_actor_lookup(str(rk)).lower()) if t]
                        if spk_clean_lk in rk_tokens:
                            rk_hits.append(rv)
                    if len(rk_hits) == 1:
                        character_registry_entry = rk_hits[0]

        spk_gender = None
        spk_age_class = None
        spk_speech_style = ""
        spk_dialect = ""
        spk_desc = ""

        if character_dossier:
            if isinstance(character_dossier, dict):
                spk_gender = character_dossier.get("gender") or character_dossier.get("apparent_gender")
                spk_age_class = character_dossier.get("age_class")
                spk_speech_style = character_dossier.get("speech_style_pl", "") or ""
                spk_dialect = character_dossier.get("dialect_category", "") or ""
                spk_desc = character_dossier.get("age_and_role", "") or character_dossier.get("description", "") or ""
            else:
                spk_gender = getattr(character_dossier, "gender", None) or getattr(character_dossier, "apparent_gender", None)
                spk_age_class = getattr(character_dossier, "age_class", None)
                spk_speech_style = getattr(character_dossier, "speech_style_pl", "") or ""
                spk_dialect = getattr(character_dossier, "dialect_category", "") or ""
                spk_desc = getattr(character_dossier, "age_and_role", "") or ""

        if character_registry_entry:
            if isinstance(character_registry_entry, dict):
                if not spk_gender:
                    spk_gender = character_registry_entry.get("gender")
                spk_age_class = spk_age_class or character_registry_entry.get("age_class")
                spk_desc = spk_desc or character_registry_entry.get("description", "")
                spk_speech_style = spk_speech_style or character_registry_entry.get("speech_style_pl", "")
                spk_dialect = spk_dialect or character_registry_entry.get("dialect_category", "")
            else:
                spk_desc = spk_desc or str(character_registry_entry)

        if (not spk_gender or str(spk_gender).upper() in ("UNKNOWN", "NONE", "")) and series_bible and speaker_name:
            if hasattr(series_bible, "get_character_gender"):
                spk_gender = series_bible.get_character_gender(speaker_name)
                if (not spk_gender or str(spk_gender).upper() in ("UNKNOWN", "NONE", "")) and spk_clean_lk and spk_clean_lk != speaker_name.lower():
                    spk_gender = series_bible.get_character_gender(_clean_actor_lookup(speaker_name))
            if hasattr(series_bible, "get_character_age_class") and not spk_age_class:
                spk_age_class = series_bible.get_character_age_class(speaker_name)

        gen_norm = str(spk_gender or "").upper()
        spk_desc_low = str(spk_desc or "").lower()
        if gen_norm in ("MALE", "MASCULINE"):
            is_male, is_female = True, False
        elif gen_norm in ("FEMALE", "FEMININE"):
            is_male, is_female = False, True
        else:
            is_male = bool(re.search(r"\b(?:mężczyzna|mezczyzna|chłopak|chlopak|boy|male)\b", spk_desc_low))
            is_female = bool(re.search(r"\b(?:kobieta|dziewczyna|girl|female)\b", spk_desc_low))
            if is_male and is_female:
                is_male, is_female = False, False
        age_str = str(spk_age_class or "").upper()
        is_elderly = "ELDERLY" in age_str or any(w in spk_desc_low for w in ["staruszek", "starzec", "senior", "elderly"])

        # Standard 15.1 (DOM-1, STEP 0): Hard gender compatibility barrier BEFORE all other rules
        if is_female and any(k in reg_low for k in ("rodzaj męski", "rodzaj meski", "chłopięcy", "chlopiecy", "młodzieńczy / chłopięcy", "mlodzienczy / chlopiecy")):
            return None
        if is_male and any(k in reg_low for k in ("rodzaj żeński", "rodzaj zenski", "dziewczęcy", "dziewczecy", "wojowniczki", "damy", "ojou-sama", "arystokratyczny / ojou")):
            return None

        # Standard 15.0b-3 (RC-OFF-4) / 15.1 (DOM-1): Disjoint genre/era & character-profile consistency matrix
        combined_style_notes = f"{spk_speech_style} {spk_dialect} {spk_desc}".lower()
        era_context_str = f"{setting_era or ''} {combined_style_notes}".lower()
        is_hist_court_or_fantasy = bool(
            re.search(
                r"(?:historyczn|feudal|średniowiecz|sredniowiecz|medieval|dwór|dwor|dworsk|"
                r"cesar|dynasti|starożytn|starozytn|fantasy|królestw|krolestw|pałac|palac|"
                r"kingdom|court|imperial)",
                era_context_str,
                re.IGNORECASE,
            )
        )
        is_modern_school_or_sol = (not is_hist_court_or_fantasy) and bool(
            re.search(
                r"(?:współczesn|wspolczesn|liceum|szkoł|szkoln|szkol|gimnazj|slice of life|"
                r"okruchy życia|okruchy zycia|komedia romantyczna|tokio|tokyo|biur|korporac|"
                r"modern|office|high school|school)",
                era_context_str,
                re.IGNORECASE,
            )
        )

        # 1. Rejestr dziewczęcy
        if "dziewcz" in reg_low:
            if is_male or is_elderly:
                return None
            if not is_female:
                return None
            if is_elderly or "SENIOR" in age_str:
                return None

        # 1b. Stylizowany rejestr wojowniczki (-aru/-yaru): strictly female + explicit profile or JP marker
        if "wojowniczki" in reg_low or "-aru/-yaru" in reg_low:
            if not is_female:
                return None
            has_war_idiolect_prof = bool(
                re.search(
                    r"(?:-aru|-yaru|idiolekt|wojownicz|ekspresyjn\w*\s+styliz|archaizow\w*\s+końcówk|potoczyst\w*\s+składni)",
                    combined_style_notes,
                    re.IGNORECASE,
                )
            )
            has_war_idiolect_jp = bool(
                re.search(
                    r"(?:頼んでるある|はずある|だけある|ことある|何やるか|いいやる|いけなやる|ないやるね|なおらないやる|"
                    r"(?:だ|です|する|ない|る)(?:ある|アル)(?:[。！？!\?\s]|$))",
                    audio_jp or "",
                )
            )
            if not (has_war_idiolect_prof or has_war_idiolect_jp):
                return None

        # 2. Szorstki żołnierski / Bojowy (opt-in in non-combat contexts)
        if any(k in reg_low for k in ["żołnierski", "zolnierski", "bojowy", "szorstki"]):
            is_courtly_or_high = any(w in combined_style_notes for w in [
                "dworski", "arystokrat", "wysoki", "formaln", "urzędow", "szlacheck", "eleganck",
                "noble", "court", "formal", "cywil", "służ", "sluz", "eunuch", "cesarz", "król", "krol",
                "książ", "ksiaz", "małżonk", "malzonk", "władc", "wladc", "uczni", "uczen", "nauczyciel",
            ])
            has_battle_cry = any(w in str(prosody_tags).lower() for w in [
                "krzyk bojowy", "silne wzburzenie", "wzburzenie emocjonalne", "krzyk", "shout", "battle cry", "high arousal"
            ])
            has_military_or_delinquent_profile = bool(
                re.search(
                    r"(?:żołnier|zolnier|wojsk|wojown|najemni|delinkw|gang|yakuza|szorstk|bojow|"
                    r"rycerz|gladiator|bandyt|pirat|ochroniarz|soldier|warrior|mercenary|knight|"
                    r"fighter|delinquent|rough)",
                    combined_style_notes,
                    re.IGNORECASE,
                )
            )
            if not has_battle_cry and not has_military_or_delinquent_profile:
                if is_courtly_or_high or is_modern_school_or_sol or is_hist_court_or_fantasy:
                    return None
                if is_female:
                    return None
            if is_female and not any(w in combined_style_notes for w in ["żołnier", "wojownicz", "szorstk", "chłopczyc", "delinkwent", "tomboy", "rough", "soldier", "warrior"]) and not has_battle_cry:
                return None

        # 3. Feudalny poddańczy / Wasal
        if any(k in reg_low for k in ["feudalny", "poddańcz", "poddancz", "wasal"]):
            if not is_hist_court_or_fantasy:
                return None
            audio_jp_low = (audio_jp or "").lower()
            clean_en_low = (clean_en or "").lower()
            is_polite_formula = any(k in audio_jp_low for k in [
                "ohayou", "gozaimasu", "moushiwake", "shitsurei", "おはよう", "申し訳", "失礼", "arigatou", "ありがとう"
            ]) or any(k in clean_en_low for k in ["good morning", "excuse me", "pardon", "sorry", "thank you"])
            if is_polite_formula:
                has_feudal_archaisms = any(k in audio_jp_low for k in [
                    "-dono", "dono", "殿", "koushaku", "公爵", "danshaku", "男爵", "sessha", "拙者", "de gozaru", "gozaru", "でござる", "kashikomari", "畏まり", "uesama", "上様"
                ])
                if not has_feudal_archaisms:
                    return None

        # 3b. Młodzieżowy / Swobodny (blokowany w realiach historycznych/dworskich/fantasy bez jawnego slangu w profilu)
        if any(k in reg_low for k in ["młodzieżow", "mlodziezow", "swobodny"]):
            has_slang_or_street_profile = bool(
                re.search(
                    r"(?:slang|uliczn|młodzieżow|mlodziezow|potoczn|buntowni|łobuz|lobuz|street|colloquial)",
                    combined_style_notes,
                    re.IGNORECASE,
                )
            )
            if is_hist_court_or_fantasy and not has_slang_or_street_profile:
                return None

        # 3c. Arystokratyczny / Ojou-sama (wymaga sygnału arystokracji/dworu lub historycznej postaci żeńskiej)
        if any(k in reg_low for k in ["arystokrat", "ojou-sama", "ojou"]):
            has_aristocratic_profile = bool(
                re.search(
                    r"(?:arystokrat|szlach|dam|ojou|eleganck|dystyngow|księżn|ksiezn|"
                    r"hrabi|lady|noble|dworsk|królew|krolew|cesarz|małżonk|malzonk)",
                    combined_style_notes,
                    re.IGNORECASE,
                )
            )
            has_street_or_vulgar = bool(
                re.search(
                    r"(?:wulgar|uliczn|grubiań|grubian|slang|delinkw|street|rough)",
                    combined_style_notes,
                    re.IGNORECASE,
                )
            )
            if not (has_aristocratic_profile or (is_hist_court_or_fantasy and is_female and not has_street_or_vulgar)):
                return None

        # 4. Wszystkie 7 rejestrów gwarowych / półświatka (Standard 15.1 DOM-1: bezpieczny opt-in)
        if re.search(r"gwarowy|półświatka|polswiatka", reg_low):
            dialect_cat_low = str(spk_dialect or "").strip().lower()
            is_no_dialect = (not dialect_cat_low) or any(w in dialect_cat_low for w in (
                "brak", "none", "standard", "polszczyzna literacka", "dworska"
            ))
            audio_jp_raw = audio_jp or ""
            audio_jp_low = audio_jp_raw.lower()
            strong_dialect_markers_jp = (
                "ほんま", "あかん", "ばってん", "めんそーれ", "なんくるないさ",
                "でごわす", "おいでやす", "じゃけん", "たいぎい", "なまら",
                "しばれる", "したっけ", "だっちゃ", "どうじゃ", "のじゃ",
            )
            has_strong_marker = any(m in audio_jp_raw for m in strong_dialect_markers_jp) or any(
                m in audio_jp_low for m in ("douja", "noja")
            )
            if is_no_dialect and not has_strong_marker:
                return None

        return reg_str

    @classmethod
    def sanitize_aligned_whisper_transcripts(
        cls,
        events_meta: List[Dict[str, Any]],
        whisper_results: Dict[Any, Any]
    ) -> Dict[Any, Any]:
        """
        Sanityzuje i deduplikuje dopasowane transkrypcje ASR Whisper w oknach czasowych.
        1. Oczyszcza wycieki zdań ASR dla mikro-kwestii (czas <= 2200 ms, <= 2 słowa EN, > 12 znaków JP).
        2. Usuwa zduplikowane transkrypcje między różnymi mówcami, zachowując tekst dla kwestii
           o najbardziej zbliżonym budżecie sylabicznym.
        """
        if not events_meta or not whisper_results:
            return whisper_results

        # 1. Filtr nadmiarowej gęstości dla mikro-kwestii
        for ev in events_meta:
            k = ev.get("id")
            val = whisper_results.get(k)
            if val is None:
                val = whisper_results.get(str(k))
            if val is None:
                continue
            raw_txt = val.get("text", "") if isinstance(val, dict) else str(val)
            clean_jp = re.sub(r"\(.*?\)", "", raw_txt).strip()
            en_txt = ev.get("en_text") or ev.get("en") or ""
            words_en = len(re.findall(r"\b\w+\b", re.sub(r"\{.*?\}", "", en_txt)))
            dur_ms = ev.get("duration_ms", 0)
            if words_en <= 2 and dur_ms <= 2200 and len(clean_jp) > 12:
                if isinstance(val, dict):
                    val["text"] = ""
                    whisper_results[k] = val
                else:
                    whisper_results[k] = ""

        # 2. Deduplikacja między różnymi mówcami (cross-speaker duplicate bleed)
        groups: List[List[Tuple[Dict[str, Any], str, Any]]] = []
        cur_group: List[Tuple[Dict[str, Any], str, Any]] = []

        for ev in events_meta:
            k = ev.get("id")
            val = whisper_results.get(k)
            if val is None:
                val = whisper_results.get(str(k))
            raw_txt = (val.get("text", "") if isinstance(val, dict) else str(val)) if val is not None else ""
            norm_jp = re.sub(r"[\s、。！？,.!?()（）]", "", raw_txt)

            if not cur_group:
                cur_group.append((ev, norm_jp, k))
            else:
                if norm_jp and norm_jp == cur_group[-1][1]:
                    cur_group.append((ev, norm_jp, k))
                else:
                    groups.append(cur_group)
                    cur_group = [(ev, norm_jp, k)]
        if cur_group:
            groups.append(cur_group)

        for grp in groups:
            if len(grp) > 1 and grp[0][1]:
                norm_len = len(grp[0][1])
                speakers = {str(ev.get("speaker") or ev.get("speaker_name") or "").strip().lower() for ev, _, _ in grp}
                distinct_en = {
                    re.sub(r"\{.*?\}", "", str(ev.get("en_text") or ev.get("en") or "")).strip().lower()
                    for ev, _, _ in grp
                }
                should_dedup = (
                    (len(speakers) > 1 and (norm_len >= 6 or (norm_len >= 3 and len(distinct_en) > 1)))
                    or (len(speakers) == 1 and norm_len >= 6 and len(distinct_en) > 1)
                )
                if should_dedup:
                    def _syl_dev(item: Tuple[Dict[str, Any], str, Any]) -> float:
                        ev_item, norm_text, _ = item
                        en_t = ev_item.get("en_text") or ev_item.get("en") or ""
                        w_count = len(re.findall(r"\b\w+\b", re.sub(r"\{.*?\}", "", en_t)))
                        return abs(len(norm_text) - 2.2 * w_count)

                    best_item = min(grp, key=_syl_dev)
                    best_k = best_item[2]
                    for ev_item, _, item_k in grp:
                        if item_k != best_k:
                            cur_val = whisper_results.get(item_k)
                            if cur_val is None:
                                cur_val = whisper_results.get(str(item_k))
                            if isinstance(cur_val, dict):
                                cur_val["text"] = ""
                                whisper_results[item_k] = cur_val
                            else:
                                whisper_results[item_k] = ""

        return whisper_results

