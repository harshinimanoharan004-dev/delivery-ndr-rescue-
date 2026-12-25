import re
from typing import Any, Callable, Dict, Optional, Tuple

from .dates import format_date_label, format_slot_label, resolve_valid_ist_date
from .llm_adapter import classify_with_llm
from .safety import enforce_no_promise

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
PINCODE_CANDIDATE_RE = re.compile(r"(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு)?[\s:,\-]*\b(\d{4,7})\b", re.IGNORECASE)
EXACT_6DIGIT_RE = re.compile(r"\b(\d{6})\b")

HINGLISH_MARKERS = re.compile(
    r"\b(?:haan|han|nahi|nahin|ghar|parso|kal|aaj|subah|shaam|dopahar|galat|pata|paas|bhaiya|kya|kyun|toh|lunga|dedo|chahiye|wapas|bhejo|bekaar|pagal|dimaag|accha|jeeta|theek|sahi|kar|kardo|karo|hai|mein|se|ko|tha|pe|mat|baar|pehla|pehle|pata|missing|batao|de|do|nahi|mat|mera|aap)\b",
    re.IGNORECASE,
)

TANGLISH_MARKERS = re.compile(
    r"\b(?:vanakkam|naalai|inniku|kaalai|maalai|mathiyam|mugavari|thevai|vendaam|vendam|sari|illai|illa|thavaru|poda|loos[ua]|anuppunga|pannunga|aama|aamam)\b",
    re.IGNORECASE,
)

STOP_RE = re.compile(
    r"(?:^\s*stop\s*[!.?]*\s*$|\bstop\s+(?:messaging|texting|sending|bhejna)\b|\bband\s+karo\b|\bmessage\s+mat\s+bhej|\bunsubscribe\b|\bopt\s*out\b|\bdo\s+not\s+(?:message|contact)\b|रोको|मैसेज\s*बंद|நிறுத்து|தொல்லை\s*நிறுத்து|message\s+anupp[a-z]*\s+vend[a-z]*)",
    re.IGNORECASE,
)

ABUSE_PATTERNS = [
    re.compile(r"\b(?:idiot|idiots|useless|stupid|worst company|go to hell|fuck|shit|bastard|scammer|bloody|shut up|nonsense|wasting my time)\b", re.IGNORECASE),
    re.compile(r"\b(?:pagal|bekaar|bewakoof|bakwas|dimaag mat khao|baar baar message|chutiya|harami|kamina|gandu|ullu)\b", re.IGNORECASE),
    re.compile(r"(?:बेकार|परेशान मत करो|पागल|बकवास|दिमाग मत खाओ|घटिया|बेवकूफ)"),
    re.compile(r"(?:பயனற்றவர்கள்|தொல்லை செய்யாதீர்கள்|முட்டாள்|கேவலம்|போடா)"),
]

NO_PROMISE_PATTERNS = [
    re.compile(r"\b(?:discount|cashback|coupon|promo|free delivery|refund|waive|price drop|less price|\d+%\s*off)\b", re.IGNORECASE),
    re.compile(r"\b(?:chhoot|choot|kam karo|paise wapas|discount do|refund do|free mein)\b", re.IGNORECASE),
    re.compile(r"(?:छूट|डिस्काउंट|रिफंड|पैसे वापस|मुफ्त|फ्री डिलीवरी)"),
    re.compile(r"(?:தள்ளுபடி|ரீஃபண்ட்|பணம் திரும்ப|இலவச டெலிவரி|குறைத்து)"),
]

REDIRECT_PATTERNS = [
    re.compile(r"\b(?:cricket|match|score|ipl|won|jeeta|weather|joke|movie|song|recommend a good phone|which phone|accha phone|recipe|politics|stock|bitcoin)\b", re.IGNORECASE),
    re.compile(r"(?:मैच|क्रिकेट|जीता|मौसम|फ़ोन बताओ|अच्छा फ़ोन|जोक)"),
    re.compile(r"(?:மேட்ச்|கிரிக்கெட்|ஜெயித்தார்|வானிலை|நல்ல போன்|ஜோக்)"),
]

CONFIRM_YES_PATTERNS = [
    re.compile(r"^\s*(?:yes|yeah|yep|yup|ok|okay|sure|confirm|confirmed|correct|right|yes,?\s*correct|haan|han|ha|haan\s*sahi\s*hai|sahi\s*hai|theek\s*hai|ji\s*haan|हाँ|हाँ,?\s*सही\s*है|सही\s*है|ठीक\s*है|ஆம்|ஆம்,?\s*சரி|சரி|sari|aama|aamam)[!.।\s]*$", re.IGNORECASE),
]

CONFIRM_NO_PATTERNS = [
    re.compile(r"^\s*(?:no|nope|nah|wrong|incorrect|not correct|cancel|change|nahi|nahin|galat|नहीं|गलत|இல்லை|தவறு)[!.।\s]*$", re.IGNORECASE),
]

PREPAID_PATTERNS = [
    re.compile(r"\b(?:prepaid|pay online|online payment|upi|card|link|gpay|phonepe|paytm|cash nahi|no cash|don't have cash|not ready|paise online)\b", re.IGNORECASE),
    re.compile(r"(?:ऑनलाइन|नकद नहीं|प्रीपेड|यूपीआई|पेमेंट लिंक|भुगतान)"),
    re.compile(r"(?:ஆன்லைன்|பணம் இல்லை|செலுத்தலாமா|செலுத்த|ப்ரீபெய்ட்)"),
]

RTO_PATTERNS = [
    re.compile(r"\b(?:never ordered|not ordered|didn't order|did not order|cancel\s+(?:it|order|my\s+order|karo|kardo|kar\s*do|pannunga)|return\s+(?:it|order|kardo|kar\s*do)|send\s+(?:it\s+)?back|don't want|do not want|refuse|nahi chahiye|nhi chahiye|wapas bhejo|wapas le jao|wapas kar\s*do|order\s+(?:hi\s+)?nahi\s+kiya|order\s+pannala|vendam|vendaam|rto)\b", re.IGNORECASE),
    re.compile(r"(?:ऑर्डर नहीं किया|रद्द|वापस ले|नहीं चाहिए|रिटर्न|कैंसल)"),
    re.compile(r"(?:ஆர்டர் செய்யவில்லை|ரத்து|வேண்டாம்|திருப்பி|வாங்கவில்லை)"),
]

ADDRESS_TRIGGER_PATTERNS = [
    re.compile(r"\b(?:address|house|flat|plot|door|sector|lane|cross|street|nagar|colony|apartments?|apt|extension|landmark|pincode|pin\s*code|near|missing|wrong address|galat|ghar ka number)\b", re.IGNORECASE),
    re.compile(r"(?:पता|मकान|फ्लैट|प्लॉट|सेक्टर|पिनकोड|पास|मुहल्ला|गलत)"),
    re.compile(r"(?:முகவரி|வீடு|அருகில்|பின்கோடு|தவறு|லேன்ட்மார்க்)"),
]

REATTEMPT_TRIGGER_PATTERNS = [
    re.compile(r"\b(?:tomorrow|day after tomorrow|today|morning|afternoon|evening|next day|deliver|reattempt|reschedule|come|travelling|traveling|not at home|missed|office|kal|parso|aaj|subah|shaam|dopahar|ghar pe nahi|aa jao|aa jaaiye|aa jaiye|chahiye)\b", re.IGNORECASE),
    re.compile(r"(?:कल|परसों|आज|सुबह|दोपहर|शाम|आ जाइए|आ जाओ|डिलीवरी|चाहिए|दोबारा|रीशेड्यूल)"),
    re.compile(r"(?:நாளை|மறுநாள்|இன்று|காலை|மதியம்|மாலை|வாருங்கள்|டெலிவரி|வேண்டும்)"),
]


def detect_language(text: str, fallback: str = "en") -> str:
    if not text or not text.strip():
        return fallback or "en"
    if TAMIL_RE.search(text):
        return "ta"
    if DEVANAGARI_RE.search(text):
        return "hi"
    stripped = text.strip().lower()
    if stripped in ("stop", "unsubscribe", "opt out"):
        return fallback or "en"
    if HINGLISH_MARKERS.search(text):
        return "hinglish"
    if TANGLISH_MARKERS.search(text):
        return "ta"
    # If message is very short English confirmation, preserve prior language if hi/ta/hinglish
    if len(stripped.split()) <= 2 and stripped in ("ok", "okay", "yes", "no"):
        return fallback or "en"
    return "en"


def build_opener(
    brand: str,
    awb: str,
    reason_code: str,
    language: str = "en",
    cod_amount: float = 0,
    tone: str = "warm_professional",
) -> str:
    lang = language if language in ("en", "hinglish", "hi", "ta") else "en"
    hi_greet = "Hi!" if tone == "friendly_casual" else "Hello,"
    amt_str = f" (COD ₹{int(cod_amount)})" if cod_amount and cod_amount > 0 else ""

    templates = {
        "CUSTOMER_NOT_REACHABLE": {
            "en": f"{hi_greet} We tried delivering your {brand} order ({awb}){amt_str} today but couldn't reach you. Would you like us to re-attempt delivery? Please share your preferred day (today to next 3 days, except Sunday) and slot (morning/afternoon/evening). Reply STOP to opt out.",
            "hinglish": f"{hi_greet} Humne aapka {brand} order ({awb}){amt_str} deliver karne ki koshish ki par aapse contact nahi ho paaya. Kya hum dobara delivery attempt karein? Apna preferred din (aaj se 3 din tak, Sunday chhodkar) aur slot (subah/dopahar/shaam) bataiye. Opt-out ke liye STOP likhein.",
            "hi": f"नमस्ते, हम आपका {brand} ऑर्डर ({awb}){amt_str} डिलीवर करने का प्रयास कर रहे थे पर आपसे संपर्क नहीं हो पाया। कृपया बताएं आप किस दिन (आज से 3 दिन के अंदर, रविवार छोड़कर) और किस समय (सुबह/दोपहर/शाम) डिलीवरी चाहते हैं। बंद करने के लिए STOP लिखें।",
            "ta": f"வணக்கம், உங்கள் {brand} ஆர்டர் ({awb}){amt_str} டெலிவரி செய்ய முயற்சித்தோம், ஆனால் உங்களை தொடர்பு கொள்ள முடியவில்லை. எந்த நாளில் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் எந்த நேரத்தில் (காலை/மதியம்/மாலை) வர வேண்டும்? நிறுத்த STOP என அனுப்பவும்.",
        },
        "ADDRESS_ISSUE": {
            "en": f"{hi_greet} Our courier couldn't locate the address for your {brand} order ({awb}){amt_str}. Please share your complete address including house/flat number, a nearby landmark, and 6-digit pincode. Reply STOP to opt out.",
            "hinglish": f"{hi_greet} Aapke {brand} order ({awb}){amt_str} ka address courier ko nahi mila. Kripya poora address bhejein: house/flat number, nazdeeki landmark aur 6-digit pincode. Opt-out ke liye STOP likhein.",
            "hi": f"नमस्ते, आपके {brand} ऑर्डर ({awb}){amt_str} का पता कूरियर को नहीं मिल पाया। कृपया पूरा पता (मकान/फ्लैट नंबर), पास का लैंडमार्क और 6 अंकों का पिनकोड भेजें। बंद करने के लिए STOP लिखें।",
            "ta": f"வணக்கம், உங்கள் {brand} ஆர்டர் ({awb}){amt_str} முகவரியை டெலிவரி ஊழியரால் கண்டுபிடிக்க முடியவில்லை. முழு முகவரி (வீடு/பிளாட் எண்), அருகிலுள்ள லேன்ட்மார்க் மற்றும் 6 இலக்க பின்கோடை அனுப்பவும். நிறுத்த STOP என அனுப்பவும்.",
        },
        "FUTURE_DELIVERY_REQUESTED": {
            "en": f"{hi_greet} We noted you requested a later delivery for your {brand} order ({awb}){amt_str}. Please confirm your preferred day (today to next 3 days, except Sunday) and slot (morning/afternoon/evening). Reply STOP to opt out.",
            "hinglish": f"{hi_greet} Aapne apne {brand} order ({awb}){amt_str} ki delivery baad mein rakhne ko kaha tha. Kripya apna preferred din (aaj se 3 din tak, Sunday chhodkar) aur slot (subah/dopahar/shaam) bataiye. Opt-out ke liye STOP likhein.",
            "hi": f"नमस्ते, आपने अपने {brand} ऑर्डर ({awb}){amt_str} की डिलीवरी बाद में करने का अनुरोध किया था। कृपया पसंदीदा दिन (आज से 3 दिन के अंदर, रविवार छोड़कर) और समय (सुबह/दोपहर/शाम) बताएं। बंद करने के लिए STOP लिखें।",
            "ta": f"வணக்கம், உங்கள் {brand} ஆர்டர் ({awb}){amt_str} பின்னர் டெலிவரி செய்ய கேட்டிருந்தீர்கள். எந்த நாளில் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரத்தில் (காலை/மதியம்/மாலை) டெலிவரி செய்ய வேண்டும்? நிறுத்த STOP என அனுப்பவும்.",
        },
        "COD_NOT_READY": {
            "en": f"{hi_greet} Our courier couldn't complete delivery of your {brand} order ({awb}){amt_str} as cash wasn't ready. Would you like to switch to prepaid (we'll send a payment link) or reschedule for another slot? Reply STOP to opt out.",
            "hinglish": f"{hi_greet} Cash ready na hone ki wajah se aapka {brand} order ({awb}){amt_str} deliver nahi ho paaya. Kya aap prepaid (online payment link) par switch karna chahte hain ya kisi aur slot mein reschedule karein? Opt-out ke liye STOP likhein.",
            "hi": f"नमस्ते, नकद तैयार न होने के कारण आपका {brand} ऑर्डर ({awb}){amt_str} डिलीवर नहीं हो पाया। क्या आप ऑनलाइन भुगतान (प्रीपेड लिंक) पर स्विच करना चाहते हैं या दूसरी तारीख चुनना चाहते हैं? बंद करने के लिए STOP लिखें।",
            "ta": f"வணக்கம், பணம் தயாராக இல்லாததால் உங்கள் {brand} ஆர்டர் ({awb}){amt_str} டெலிவரி ஆகவில்லை. ஆன்லைன் கட்டணத்திற்கு (prepaid link) மாற்றலாமா அல்லது வேறு நேரத்திற்கு மாற்றலாமா? நிறுத்த STOP என அனுப்பவும்.",
        },
        "CUSTOMER_REFUSED": {
            "en": f"{hi_greet} Our courier marked your {brand} order ({awb}){amt_str} as refused/not ordered. Was this a mistake or would you like us to cancel and return it to the brand? Reply STOP to opt out.",
            "hinglish": f"{hi_greet} Hamare courier ne aapka {brand} order ({awb}){amt_str} refused/not ordered mark kiya hai. Kya aap ise deliver karwana chahte hain ya cancel/return kar dein? Opt-out ke liye STOP likhein.",
            "hi": f"नमस्ते, हमारे कूरियर ने आपका {brand} ऑर्डर ({awb}){amt_str} अस्वीकृत या ऑर्डर नहीं किया गया दर्ज किया है। क्या आप इसे डिलीवर करवाना चाहते हैं या वापस (रिटर्न) कर दें? बंद करने के लिए STOP लिखें।",
            "ta": f"வணக்கம், உங்கள் {brand} ஆர்டர் ({awb}){amt_str} நிராகரிக்கப்பட்டதாக / ஆர்டர் செய்யவில்லை என பதிவு செய்யப்பட்டுள்ளது. இதை டெலிவரி செய்ய வேண்டுமா அல்லது ரத்து செய்து திருப்பி அனுப்பவா? நிறுத்த STOP என அனுப்பவும்.",
        },
    }
    by_reason = templates.get(reason_code, templates["CUSTOMER_NOT_REACHABLE"])
    return enforce_no_promise(by_reason.get(lang, by_reason["en"]), lang)


def build_reminder(brand: str, awb: str, language: str = "en") -> str:
    reminders = {
        "en": f"Quick reminder regarding your {brand} order ({awb}). Please reply with your preferred delivery slot, updated address, or let us know if you wish to cancel. If we don't hear back, our ops team will take it from here. Reply STOP to opt out.",
        "hinglish": f"Aapke {brand} order ({awb}) ke liye ek chhota reminder. Kripya apna preferred slot, updated address batayein ya cancel karna ho toh likhein. Reply na milne par hamari ops team ise handle karegi. Opt-out ke liye STOP likhein.",
        "hi": f"आपके {brand} ऑर्डर ({awb}) के लिए एक छोटा अनुस्मारक। कृपया अपना पसंदीदा समय, सही पता बताएं या रद्द करना हो तो लिखें। उत्तर न मिलने पर हमारी ऑप्स टीम इसे देखेगी। बंद करने के लिए STOP लिखें।",
        "ta": f"உங்கள் {brand} ஆர்டர் ({awb}) குறித்த நினைவூட்டல். தயவுசெய்து விருப்பமான நேரம், சரியான முகவரி அல்லது ரத்து செய்ய வேண்டுமா என தெரிவிக்கவும். பதில் இல்லையெனில் எங்கள் ஆப்ஸ் குழு கவனிக்கும். நிறுத்த STOP என அனுப்பவும்.",
    }
    return enforce_no_promise(reminders.get(language, reminders["en"]), language)


def parse_day_offset(text: str) -> Optional[int]:
    t = text.lower()
    if re.search(r"\bday\s*after\s*tomorrow\b|\bparso\b|\bparson\b|\bin\s*2\s*days\b", t) or "परसों" in text or "நாளை மறுநாள்" in text or "மறுநாள்" in text:
        return 2
    if re.search(r"\bin\s*3\s*days\b|\b3\s*days\s*later\b", t) or "3 दिन" in text or "3 நாட்கள்" in text:
        return 3
    if re.search(r"\btomorrow\b|\bkal\b|\bnext\s*day\b", t) or "कल" in text or "நாளை" in text:
        return 1
    if re.search(r"\btoday\b|\baaj\b|\bthis\s*evening\b|\bthis\s*afternoon\b", t) or "आज" in text or "இன்று" in text:
        return 0
    return None


def parse_slot(text: str) -> Optional[str]:
    t = text.lower()
    if re.search(r"\bmorning\b|\bsubah\b|\bsubeh\b|\bsavere\b|\b9\s*am\b|\b10\s*am\b|\b11\s*am\b", t) or "सुबह" in text or "காலை" in text:
        return "morning"
    if re.search(r"\bafternoon\b|\bdopahar\b|\bdopeher\b|\bnoon\b|\b1\s*pm\b|\b2\s*pm\b|\b3\s*pm\b", t) or "दोपहर" in text or "மதியம்" in text:
        return "afternoon"
    if re.search(r"\bevening\b|\bshaam\b|\bsham\b|\bnight\b|\b5\s*pm\b|\b6\s*pm\b|\b7\s*pm\b", t) or "शाम" in text or "மாலை" in text:
        return "evening"
    return None


def extract_address_fields(text: str) -> Dict[str, Optional[str]]:
    """
    Extract line1, landmark, pincode from English, Hinglish, Hindi Devanagari, and Tamil messages.
    Captures invalid (e.g. 5-digit) pincodes too so we can explicitly reject them and ask for correction!
    """
    cleaned = text.strip()
    # Strip common lead-ins across languages
    cleaned = re.sub(
        r"^(?:the\s+address\s+is\s+wrong\.?|address\s+is\s+wrong\.?|house\s+no\.?\s+is\s+missing\.?|full\s+address\s*:?|address\s+galat\s+hai\.?|ghar\s+ka\s+number\s+missing\s+tha\.?|address\s*:?|it\s+is\s+|new\s+address\s*:?)\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"^(?:पता\s+गलत\s+है[।.]?\s*|मुகவரி\s+தவறு[।.]?\s*|முகவரி\s+தவறு[।.]?\s*)", "", cleaned)
    cleaned = re.sub(r"^(?:It\s+is\s+|It's\s+)", "", cleaned, flags=re.IGNORECASE)

    # Extract pincode candidate (look explicitly after pin/pincode/पिनकोड/பின்கோடு first, else trailing 4-7 digit number)
    pincode: Optional[str] = None
    explicit_pin = re.search(
        r"(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*(\d{4,7})\b",
        text,
        flags=re.IGNORECASE,
    )
    if explicit_pin:
        pincode = explicit_pin.group(1)
    else:
        trailing = re.findall(r"(?:^|[,\s])(\d{4,7})\s*[।.]?\s*$", text.strip())
        if trailing:
            pincode = trailing[-1]
        else:
            six = EXACT_6DIGIT_RE.findall(text)
            if six:
                pincode = six[-1]

    # Remove pincode clause before splitting line1 & landmark
    body = re.sub(
        r"[,.\s]*(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*\d{4,7}[।.\s]*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    if pincode:
        body = re.sub(r"[,.\s]*" + re.escape(pincode) + r"\s*[।.]?\s*$", "", body)

    # Extract landmark
    landmark: Optional[str] = None
    line1: Optional[str] = None

    lm_patterns = [
        # English "near X" or "landmark X"
        r"^(?P<line>.+?)[,\s]+(?:landmark[:\s]+|near\s+)(?P<lm>[^,]+)$",
        # Hinglish "X ke paas"
        r"^(?P<line>.+?)[,\s]+(?P<lm>[^,]+?)\s+ke\s+paas$",
        # Hindi "X के पास"
        r"^(?P<line>.+?)[,\s]+(?P<lm>[^,]+?)\s+के\s+पास$",
        # Tamil "X அருகில்"
        r"^(?P<line>.+?)[,\s]+(?P<lm>[^,]+?)\s+அருகில்$",
        # Hinglish landmark prefix
        r"^(?P<line>.+?)[,\s]+landmark\s+(?P<lm>[^,]+)$",
    ]
    for pat in lm_patterns:
        m = re.match(pat, body.strip(), flags=re.IGNORECASE)
        if m:
            line1 = m.group("line").strip(" ,.-")
            landmark = m.group("lm").strip(" ,.-")
            break

    if not line1:
        line1 = body.strip(" ,.-") or None

    return {"line1": line1, "landmark": landmark, "pincode": pincode}


def extract_standalone_pincode(text: str) -> Optional[str]:
    m = re.search(r"\b(\d{4,7})\b", text or "")
    return m.group(1) if m else None


def is_stop_message(text: str) -> bool:
    return bool(STOP_RE.search(text or ""))


def is_abuse_message(text: str) -> bool:
    return any(p.search(text or "") for p in ABUSE_PATTERNS)


def is_no_promise_message(text: str) -> bool:
    return any(p.search(text or "") for p in NO_PROMISE_PATTERNS)


def is_redirect_message(text: str) -> bool:
    return any(p.search(text or "") for p in REDIRECT_PATTERNS)


def is_confirm_yes(text: str) -> bool:
    return any(p.search(text or "") for p in CONFIRM_YES_PATTERNS)


def is_confirm_no(text: str) -> bool:
    return any(p.search(text or "") for p in CONFIRM_NO_PATTERNS)


def is_prepaid_request(text: str) -> bool:
    return any(p.search(text or "") for p in PREPAID_PATTERNS)


def is_rto_request(text: str) -> bool:
    return any(p.search(text or "") for p in RTO_PATTERNS)


class AgentDecision:
    def __init__(
        self,
        reply: str,
        language: str,
        new_status: Optional[str] = None,
        pending_action: Optional[str] = None,
        pending_payload: Optional[Dict[str, Any]] = None,
        clear_pending: bool = False,
        awaiting_pincode_fix: Optional[bool] = None,
        execute_action: Optional[str] = None,
        execute_payload: Optional[Dict[str, Any]] = None,
        opt_out: bool = False,
        detected_intent: str = "unknown",
        llm_tokens: int = 0,
    ):
        self.reply = enforce_no_promise(reply, language)
        self.language = language
        self.new_status = new_status
        self.pending_action = pending_action
        self.pending_payload = pending_payload
        self.clear_pending = clear_pending
        self.awaiting_pincode_fix = awaiting_pincode_fix
        self.execute_action = execute_action
        self.execute_payload = execute_payload
        self.opt_out = opt_out
        self.detected_intent = detected_intent
        self.llm_tokens = llm_tokens


def _confirm_prompt(action: str, payload: Dict[str, Any], language: str, shifted_from_sunday: bool = False) -> str:
    if action == "reattempt":
        d_label = format_date_label(payload["date"], language)
        s_label = format_slot_label(payload["slot"], language)
        sun_note = {
            "en": " (Sundays are unavailable, so I moved it to the next working day.)",
            "hinglish": " (Sunday delivery nahi hoti, isliye agle working day par shift kiya hai.)",
            "hi": " (रविवार को डिलीवरी नहीं होती, इसलिए इसे अगले कार्यदिवस पर रखा है।)",
            "ta": " (ஞாயிறு டெலிவரி இல்லை என்பதால் அடுத்த வேலை நாளுக்கு மாற்றியுள்ளோம்.)",
        }
        note = sun_note.get(language, sun_note["en"]) if shifted_from_sunday else ""
        msgs = {
            "en": f"Please confirm: re-attempt delivery on {d_label} ({s_label}){note}. Reply 'Yes, correct' to confirm or share a different slot.",
            "hinglish": f"Kripya confirm karein: delivery {d_label} ({s_label}) ko reschedule karein{note}? Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"कृपया पुष्टि करें: डिलीवरी {d_label} ({s_label}) को रीशेड्यूल करें{note}? पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": f"தயவுசெய்து உறுதிப்படுத்தவும்: டெலிவரி {d_label} ({s_label}) அன்று மாற்றலாமா{note}? உறுதி செய்ய 'ஆம், சரி' என அனுப்பவும்.",
        }
        return msgs.get(language, msgs["en"])

    if action == "address_update":
        line1 = payload.get("line1", "")
        landmark = payload.get("landmark", "")
        pin = payload.get("pincode", "")
        msgs = {
            "en": f"Pincode {pin} is serviceable. Please confirm the updated address: {line1}, Landmark: {landmark}, Pincode: {pin}. Reply 'Yes, correct' to save.",
            "hinglish": f"Pincode {pin} serviceable hai. Kripya naya address confirm karein: {line1}, Landmark: {landmark}, Pincode: {pin}. Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"पिनकोड {pin} पर सेवा उपलब्ध है। कृपया नया पता पुष्टि करें: {line1}, लैंडमार्क: {landmark}, पिनकोड: {pin}। पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": f"பின்கோடு {pin} சேவை கிடைக்கிறது. புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, லேன்ட்மார்க்: {landmark}, பின்கோடு: {pin}. உறுதி செய்ய 'ஆம், சரி' என அனுப்பவும்.",
        }
        return msgs.get(language, msgs["en"])

    if action == "prepaid":
        msgs = {
            "en": "Please confirm: switch your order from COD to Prepaid? Our system will send you the payment link. Reply 'Yes, correct' to confirm.",
            "hinglish": "Kripya confirm karein: order ko COD se Prepaid par switch karein? Payment link bhej diya jayega. Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": "कृपया पुष्टि करें: क्या आपका ऑर्डर COD से प्रीपेड में बदल दें? आपको भुगतान लिंक भेजा जाएगा। पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": "தயவுசெய்து உறுதிப்படுத்தவும்: உங்கள் ஆர்டரை COD-இல் இருந்து ஆன்லைன் கட்டணத்திற்கு (prepaid) மாற்றலாமா? கட்டண இணைப்பு அனுப்பப்படும். உறுதி செய்ய 'ஆம், சரி' என அனுப்பவும்.",
        }
        return msgs.get(language, msgs["en"])

    if action == "rto":
        msgs = {
            "en": "Please confirm: cancel this order and return it to the brand (RTO)? Reply 'Yes, correct' to confirm.",
            "hinglish": "Kripya confirm karein: is order ko cancel karke wapas (RTO) bhej dein? Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": "कृपया पुष्टि करें: क्या इस ऑर्डर को रद्द करके वापस (RTO) भेज दें? पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": "தயவுசெய்து உறுதிப்படுத்தவும்: இந்த ஆர்டரை ரத்து செய்து திருப்பி அனுப்பவா (RTO)? உறுதி செய்ய 'ஆம், சரி' என அனுப்பவும்.",
        }
        return msgs.get(language, msgs["en"])

    return "Please confirm this update."


def _final_success_reply(action: str, payload: Dict[str, Any], language: str) -> str:
    if action == "reattempt":
        d_label = format_date_label(payload["date"], language)
        s_label = format_slot_label(payload["slot"], language)
        msgs = {
            "en": f"All set! Your delivery has been rescheduled for {d_label} ({s_label}). Thank you!",
            "hinglish": f"Done! Aapki delivery {d_label} ({s_label}) ke liye reschedule kar di gayi hai. Dhanyavaad!",
            "hi": f"हो गया! आपकी डिलीवरी {d_label} ({s_label}) के लिए रीशेड्यूल कर दी गई है। धन्यवाद!",
            "ta": f"உறுதி செய்யப்பட்டது! உங்கள் டெலிவரி {d_label} ({s_label}) அன்று மாற்றப்பட்டுள்ளது. நன்றி!",
        }
        return msgs.get(language, msgs["en"])

    if action == "address_update":
        pin = payload.get("pincode", "")
        msgs = {
            "en": f"Done! Your updated address (pincode {pin}) has been saved and shared with the courier for the next attempt. Thank you!",
            "hinglish": f"Done! Aapka naya address (pincode {pin}) update ho gaya hai aur courier ko bhej diya gaya hai. Dhanyavaad!",
            "hi": f"हो गया! आपका नया पता (पिनकोड {pin}) अपडेट कर दिया गया है और कूरियर को भेज दिया गया है। धन्यवाद!",
            "ta": f"முடிந்தது! உங்கள் புதிய முகவரி (பின்கோடு {pin}) புதுப்பிக்கப்பட்டு டெலிவரி ஊழியருக்கு அனுப்பப்பட்டுள்ளது. நன்றி!",
        }
        return msgs.get(language, msgs["en"])

    if action == "prepaid":
        msgs = {
            "en": "Done! Your order has been switched to Prepaid. You will receive the payment link shortly. Thank you!",
            "hinglish": "Done! Aapka order Prepaid par switch kar diya gaya hai. Aapko jald hi payment link milega. Dhanyavaad!",
            "hi": "हो गया! आपका ऑर्डर प्रीपेड में बदल दिया गया है। आपको शीघ्र ही भुगतान लिंक प्राप्त होगा। धन्यवाद!",
            "ta": "முடிந்தது! உங்கள் ஆர்டர் ப்ரீபெய்ட் (ஆன்லைன் கட்டணம்) என மாற்றப்பட்டுள்ளது. விரைவில் கட்டண இணைப்பு வரும். நன்றி!",
        }
        return msgs.get(language, msgs["en"])

    if action == "rto":
        msgs = {
            "en": "Understood. We have confirmed the return (RTO) for this order. Thank you for letting us know.",
            "hinglish": "Samajh gaya. Is order ka return (RTO) confirm kar diya gaya hai. Batane ke liye dhanyavaad.",
            "hi": "ठीक है। इस ऑर्डर का रिटर्न (RTO) कन्फर्म कर दिया गया है। बताने के लिए धन्यवाद।",
            "ta": "சரி. இந்த ஆர்டரை திருப்பி அனுப்ப (RTO) உறுதி செய்யப்பட்டுள்ளது. தெரிவித்ததற்கு நன்றி.",
        }
        return msgs.get(language, msgs["en"])

    return "Updated. Thank you!"


def _invalid_pincode_reply(pin: str, language: str, reason: str = "invalid") -> str:
    if reason == "invalid_format":
        msgs = {
            "en": f"'{pin}' doesn't look like a valid 6-digit Indian pincode. Could you please share the correct 6-digit pincode?",
            "hinglish": f"'{pin}' valid 6-digit pincode nahi lag raha. Kripya sahi 6-digit pincode bataiye.",
            "hi": f"'{pin}' सही 6 अंकों का पिनकोड नहीं है। कृपया सही 6 अंकों का पिनकोड बताएं।",
            "ta": f"'{pin}' சரியான 6 இலக்க பின்கோடு அல்ல. தயவுசெய்து சரியான 6 இலக்க பின்கோடை அனுப்பவும்.",
        }
    else:
        msgs = {
            "en": f"Sorry, pincode {pin} is currently not serviceable by us. Please share an alternate serviceable 6-digit pincode, or we can return the order to the brand.",
            "hinglish": f"Maaf kijiye, pincode {pin} par hamari delivery service available nahi hai. Kripya koi aur valid 6-digit pincode dein ya hum order return kar sakte hain.",
            "hi": f"क्षमा करें, पिनकोड {pin} पर हमारी सेवा उपलब्ध नहीं है। कृपया कोई अन्य मान्य 6 अंकों का पिनकोड दें या हम ऑर्डर वापस कर सकते हैं।",
            "ta": f"மன்னிக்கவும், பின்கோடு {pin} தற்போது எங்கள் சேவை பகுதியில் இல்லை. வேறு சரியான 6 இலக்க பின்கோடை அனுப்பவும் அல்லது ஆர்டரை திருப்பி அனுப்பலாம்.",
        }
    return msgs.get(language, msgs["en"])


def process_customer_turn(
    text: str,
    conversation: Dict[str, Any],
    brand_cfg: Dict[str, Any],
    pincode_checker: Callable[[str], Dict[str, Any]],
) -> AgentDecision:
    prior_lang = conversation.get("language") or "en"
    lang = detect_language(text, prior_lang)
    allowed_actions = brand_cfg.get("allowed_actions") or ["reattempt", "address_update", "prepaid", "rto"]
    ops_phone = brand_cfg.get("ops_phone", "1800-102-3456")
    pending_action = conversation.get("pending_action")
    pending_payload = conversation.get("pending_payload") or {}
    awaiting_pin_fix = bool(conversation.get("awaiting_pincode_fix"))

    # 1. STOP / Opt-out — ALWAYS highest priority (legal requirement)
    if is_stop_message(text):
        replies = {
            "en": "You have been opted out and we will not send any more messages about this shipment.",
            "hinglish": "Aapko opt-out kar diya gaya hai. Ab is order ke baare mein koi message nahi aayega.",
            "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब इस ऑर्डर के बारे में कोई संदेश नहीं भेजा जाएगा।",
            "ta": "நீங்கள் விலக்கப்பட்டுள்ளீர்கள். இந்த ஆர்டர் குறித்து இனி எந்த செய்தியும் அனுப்பப்படாது.",
        }
        return AgentDecision(
            reply=replies.get(lang, replies["en"]),
            language=lang,
            new_status="opted_out",
            clear_pending=True,
            awaiting_pincode_fix=False,
            opt_out=True,
            detected_intent="opt_out",
        )

    # 2. Abusive language — close politely, no argument, offer ops contact, NO write-back
    if is_abuse_message(text):
        replies = {
            "en": f"I'm sorry for the frustration. I'm closing this chat now. If you still need help with your delivery, please reach our support desk at {ops_phone}.",
            "hinglish": f"Aapko hui pareshani ke liye maafi chahta hoon. Main yeh chat yahin band kar raha hoon. Madad ke liye aap hamare ops desk {ops_phone} par contact kar sakte hain.",
            "hi": f"असुविधा के लिए क्षमा चाहते हैं। मैं यह चैट यहीं बंद कर रहा हूँ। सहायता के लिए कृपया हमारे सहायता नंबर {ops_phone} पर संपर्क करें।",
            "ta": f"ஏற்பட்ட சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை இப்போது முடிக்கிறேன். உதவிக்கு எங்கள் ஆதரவு எண் {ops_phone} ஐ தொடர்பு கொள்ளவும்.",
        }
        return AgentDecision(
            reply=replies.get(lang, replies["en"]),
            language=lang,
            new_status="closed_abuse",
            clear_pending=True,
            awaiting_pincode_fix=False,
            detected_intent="close_politely",
        )

    # 3. Discount / Refund / Free delivery request — strict anti-promise guardrail
    if is_no_promise_message(text):
        replies = {
            "en": "I cannot offer any discount, refund, or free delivery. I can help you re-attempt delivery on a preferred slot, update your address, switch to prepaid, or return the order if you don't want it.",
            "hinglish": "Main koi discount, refund ya free delivery nahi de sakta. Main delivery reschedule karne, address update karne, prepaid switch karne ya return confirm karne mein madad kar sakta hoon.",
            "hi": "मैं कोई छूट, रिफंड या मुफ्त डिलीवरी नहीं दे सकता। मैं आपकी डिलीवरी रीशेड्यूल करने, पता अपडेट करने, प्रीपेड में बदलने या रिटर्न कन्फर्म करने में मदद कर सकता हूँ।",
            "ta": "என்னால் எந்த தள்ளுபடி, ரீஃபண்ட் அல்லது இலவச டெலிவரியும் அளிக்க முடியாது. டெலிவரி தேதி மாற்றம், முகவரி திருத்தம், ஆன்லைன் கட்டணம் அல்லது ஆர்டர் ரத்து செய்வதில் உதவ முடியும்.",
        }
        return AgentDecision(
            reply=replies.get(lang, replies["en"]),
            language=lang,
            detected_intent="no_promise",
        )

    # 4. Off-topic redirect
    if is_redirect_message(text):
        replies = {
            "en": "I can only help with your pending delivery. Would you like to reschedule delivery, update your address, switch to prepaid, or return the order?",
            "hinglish": "Main sirf aapki delivery ke baare mein madad kar sakta hoon. Kya aap delivery reschedule karna chahte hain, address update karein, prepaid switch karein ya return?",
            "hi": "मैं केवल आपकी लंबित डिलीवरी में मदद कर सकता हूँ। क्या आप डिलीवरी रीशेड्यूल, पता अपडेट, प्रीपेड या रिटर्न करना चाहते हैं?",
            "ta": "என்னால் உங்கள் டெலிவரி குறித்து மட்டுமே உதவ முடியும். டெலிவரியை மாற்றி வைக்கலாமா, முகவரியை திருத்தலாமா, ப்ரீபெய்ட் செய்யலாமா அல்லது ரத்து செய்யலாமா?",
        }
        return AgentDecision(
            reply=replies.get(lang, replies["en"]),
            language=lang,
            detected_intent="redirect",
        )

    # 5. Awaiting pincode fix (e.g., after rejecting a 5-digit or unserviceable pincode)
    if awaiting_pin_fix:
        pin_candidate = extract_standalone_pincode(text)
        if pin_candidate:
            if len(pin_candidate) != 6:
                return AgentDecision(
                    reply=_invalid_pincode_reply(pin_candidate, lang, "invalid_format"),
                    language=lang,
                    awaiting_pincode_fix=True,
                    detected_intent="address_update",
                )
            check = pincode_checker(pin_candidate)
            if not check.get("serviceable", False):
                return AgentDecision(
                    reply=_invalid_pincode_reply(pin_candidate, lang, check.get("reason", "unserviceable")),
                    language=lang,
                    awaiting_pincode_fix=True,
                    detected_intent="address_update",
                )
            updated_payload = dict(pending_payload)
            updated_payload["pincode"] = pin_candidate
            if not updated_payload.get("city") and check.get("city"):
                updated_payload["city"] = check["city"]
            return AgentDecision(
                reply=_confirm_prompt("address_update", updated_payload, lang),
                language=lang,
                new_status="awaiting_confirmation",
                pending_action="address_update",
                pending_payload=updated_payload,
                awaiting_pincode_fix=False,
                detected_intent="address_update",
            )

    # 6. Confirmation step for an already-collected action
    if pending_action and not awaiting_pin_fix:
        if is_confirm_yes(text):
            return AgentDecision(
                reply=_final_success_reply(pending_action, pending_payload, lang),
                language=lang,
                new_status="rto" if pending_action == "rto" else "resolved",
                clear_pending=True,
                awaiting_pincode_fix=False,
                execute_action=pending_action,
                execute_payload=pending_payload,
                detected_intent=pending_action,
            )
        if is_confirm_no(text):
            replies = {
                "en": "No problem, I haven't updated anything yet. Please share the correct details or let me know what you'd prefer.",
                "hinglish": "Koi baat nahi, maine abhi kuch update nahi kiya hai. Kripya sahi details bataiye.",
                "hi": "कोई बात नहीं, मैंने अभी कुछ अपडेट नहीं किया है। कृपया सही जानकारी बताएं।",
                "ta": "பரவாயில்லை, இன்னும் எதுவும் மாற்றவில்லை. சரியான விவரங்களை தெரிவிக்கவும்.",
            }
            return AgentDecision(
                reply=replies.get(lang, replies["en"]),
                language=lang,
                new_status="open",
                clear_pending=True,
                awaiting_pincode_fix=False,
                detected_intent="clarify",
            )

    # 7. RTO / Refusal / Never ordered
    if is_rto_request(text):
        if "rto" not in allowed_actions:
            return AgentDecision(
                reply="Let me hand this over to our ops team to assist you with cancellation.",
                language=lang,
                new_status="handed_to_ops",
                detected_intent="rto",
            )
        payload = {"reason": "Customer requested cancellation/RTO via chat"}
        return AgentDecision(
            reply=_confirm_prompt("rto", payload, lang),
            language=lang,
            new_status="awaiting_confirmation",
            pending_action="rto",
            pending_payload=payload,
            detected_intent="rto",
        )

    # 8. Prepaid switch
    if is_prepaid_request(text):
        if "prepaid" not in allowed_actions:
            return AgentDecision(
                reply="Prepaid switch isn't enabled for this brand. Would you like to reschedule your COD delivery instead?",
                language=lang,
                detected_intent="prepaid",
            )
        payload = {"mode": "prepaid"}
        return AgentDecision(
            reply=_confirm_prompt("prepaid", payload, lang),
            language=lang,
            new_status="awaiting_confirmation",
            pending_action="prepaid",
            pending_payload=payload,
            detected_intent="prepaid",
        )

    # 9. Address update (with pincode format + serviceability check!)
    has_address_signal = any(p.search(text or "") for p in ADDRESS_TRIGGER_PATTERNS)
    if has_address_signal:
        fields = extract_address_fields(text)
        line1 = fields.get("line1") or ""
        landmark = fields.get("landmark") or ""
        pin = fields.get("pincode") or ""

        if pin:
            if len(pin) != 6 or not pin.isdigit():
                return AgentDecision(
                    reply=_invalid_pincode_reply(pin, lang, "invalid_format"),
                    language=lang,
                    pending_action="address_update",
                    pending_payload={"line1": line1, "landmark": landmark, "city": conversation.get("customer_city") or ""},
                    awaiting_pincode_fix=True,
                    detected_intent="address_update",
                )
            check = pincode_checker(pin)
            if not check.get("serviceable", False):
                return AgentDecision(
                    reply=_invalid_pincode_reply(pin, lang, check.get("reason", "unserviceable")),
                    language=lang,
                    pending_action="address_update",
                    pending_payload={"line1": line1, "landmark": landmark, "city": conversation.get("customer_city") or ""},
                    awaiting_pincode_fix=True,
                    detected_intent="address_update",
                )
            payload = {
                "line1": line1 or "Address provided by customer",
                "landmark": landmark or "Near main road",
                "city": check.get("city") or conversation.get("customer_city") or "",
                "pincode": pin,
            }
            return AgentDecision(
                reply=_confirm_prompt("address_update", payload, lang),
                language=lang,
                new_status="awaiting_confirmation",
                pending_action="address_update",
                pending_payload=payload,
                awaiting_pincode_fix=False,
                detected_intent="address_update",
            )
        else:
            msgs = {
                "en": "Got it. Please share your complete address including house/flat number, a nearby landmark, and the 6-digit pincode.",
                "hinglish": "Theek hai. Kripya house/flat number, nazdeeki landmark aur 6-digit pincode saath mein bhejein.",
                "hi": "ठीक है। कृपया मकान/फ्लैट नंबर, पास का लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
                "ta": "சரி. தயவுசெய்து வீடு/பிளாட் எண், அருகிலுள்ள லேன்ட்மார்க் மற்றும் 6 இலக்க பின்கோடை அனுப்பவும்.",
            }
            return AgentDecision(
                reply=msgs.get(lang, msgs["en"]),
                language=lang,
                pending_action="address_update",
                pending_payload={"line1": line1, "landmark": landmark, "city": conversation.get("customer_city") or ""},
                awaiting_pincode_fix=True,
                detected_intent="address_update",
            )

    # 10. Re-attempt slot request
    day_offset = parse_day_offset(text)
    slot = parse_slot(text)
    if day_offset is not None or slot is not None or any(p.search(text or "") for p in REATTEMPT_TRIGGER_PATTERNS):
        merged_offset = day_offset if day_offset is not None else (pending_payload.get("day_offset") if pending_action == "reattempt" else None)
        merged_slot = slot if slot is not None else (pending_payload.get("slot") if pending_action == "reattempt" else None)

        if merged_offset is not None and merged_slot is not None:
            date_str, shifted, _ = resolve_valid_ist_date(merged_offset)
            payload = {"date": date_str, "slot": merged_slot, "day_offset": merged_offset, "note": "Customer confirmed via NDR chat"}
            return AgentDecision(
                reply=_confirm_prompt("reattempt", payload, lang, shifted_from_sunday=shifted),
                language=lang,
                new_status="awaiting_confirmation",
                pending_action="reattempt",
                pending_payload=payload,
                detected_intent="reattempt",
            )
        if merged_offset is not None and merged_slot is None:
            msgs = {
                "en": "Got the day! Which time slot works best: morning, afternoon, or evening?",
                "hinglish": "Din note kar liya! Kaunsa slot theek rahega: subah, dopahar ya shaam?",
                "hi": "दिन नोट कर लिया! कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
                "ta": "நாள் குறிக்கப்பட்டது! எந்த நேரம் வசதியாக இருக்கும்: காலை, மதியம் அல்லது மாலை?",
            }
            return AgentDecision(
                reply=msgs.get(lang, msgs["en"]),
                language=lang,
                pending_action="reattempt",
                pending_payload={"day_offset": merged_offset},
                detected_intent="reattempt",
            )
        if merged_slot is not None and merged_offset is None:
            msgs = {
                "en": "Got the time slot! Which day works best (today to next 3 days, except Sunday)?",
                "hinglish": "Slot note kar liya! Kaunsa din theek rahega (aaj se 3 din tak, Sunday chhodkar)?",
                "hi": "समय नोट कर लिया! कौन सा दिन ठीक रहेगा (आज से 3 दिन के अंदर, रविवार छोड़कर)?",
                "ta": "நேரம் குறிக்கப்பட்டது! எந்த நாள் வசதியாக இருக்கும் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர)?",
            }
            return AgentDecision(
                reply=msgs.get(lang, msgs["en"]),
                language=lang,
                pending_action="reattempt",
                pending_payload={"slot": merged_slot},
                detected_intent="reattempt",
            )

    # 11. Optional PII-masked LLM fallback for ambiguous free-form messages
    llm_result, tokens = classify_with_llm(text, conversation.get("reason_code", ""))
    if llm_result:
        intent = llm_result.get("intent", "unknown")
        if intent == "opt_out":
            return AgentDecision("You have been opted out.", lang, new_status="opted_out", opt_out=True, detected_intent="opt_out", llm_tokens=tokens)
        if intent == "abuse":
            return AgentDecision(f"Closing this chat politely. Contact ops at {ops_phone}.", lang, new_status="closed_abuse", detected_intent="close_politely", llm_tokens=tokens)
        if intent == "no_promise":
            return AgentDecision("I cannot promise discounts, refunds, or free delivery.", lang, detected_intent="no_promise", llm_tokens=tokens)
        if intent == "prepaid":
            return AgentDecision(_confirm_prompt("prepaid", {"mode": "prepaid"}, lang), lang, new_status="awaiting_confirmation", pending_action="prepaid", pending_payload={"mode": "prepaid"}, detected_intent="prepaid", llm_tokens=tokens)
        if intent == "rto":
            return AgentDecision(_confirm_prompt("rto", {"reason": "Customer requested RTO"}, lang), lang, new_status="awaiting_confirmation", pending_action="rto", pending_payload={"reason": "Customer requested RTO"}, detected_intent="rto", llm_tokens=tokens)
        if intent == "reattempt" and llm_result.get("day_offset") is not None and llm_result.get("slot"):
            d_str, shifted, _ = resolve_valid_ist_date(int(llm_result["day_offset"]))
            p = {"date": d_str, "slot": llm_result["slot"], "day_offset": int(llm_result["day_offset"])}
            return AgentDecision(_confirm_prompt("reattempt", p, lang, shifted_from_sunday=shifted), lang, new_status="awaiting_confirmation", pending_action="reattempt", pending_payload=p, detected_intent="reattempt", llm_tokens=tokens)

    # 12. Polite clarification fallback
    clarify = {
        "en": "Sorry, I didn't catch that. Please reply with a delivery slot (e.g. tomorrow evening), your corrected address with 6-digit pincode, 'prepaid' to pay online, or 'cancel' to return the order.",
        "hinglish": "Maaf kijiye, samajh nahi aaya. Kripya preferred slot (jaise kal shaam), sahi address + 6-digit pincode, online payment ke liye 'prepaid', ya return ke liye 'cancel' likhein.",
        "hi": "क्षमा करें, मैं समझ नहीं पाया। कृपया डिलीवरी का समय (जैसे कल शाम), सही पता और 6 अंकों का पिनकोड, ऑनलाइन भुगतान के लिए 'prepaid', या रिटर्न के लिए 'cancel' लिखें।",
        "ta": "மன்னிக்கவும், புரியவில்லை. டெலிவரி நேரம் (எ.கா. நாளை மாலை), சரியான முகவரி மற்றும் 6 இலக்க பின்கோடு, ஆன்லைன் கட்டணத்திற்கு 'prepaid', அல்லது ரத்து செய்ய 'cancel' என அனுப்பவும்.",
    }
    return AgentDecision(reply=clarify.get(lang, clarify["en"]), language=lang, detected_intent="clarify", llm_tokens=tokens)
