import re
from typing import List, Dict, Tuple, Any

# Roman Urdu to Standard Medical Symptom Mapping Dictionary
ROMAN_URDU_LEXICON = {
    # Head & Neurological
    "sar dard": "headache",
    "sir me dard": "headache",
    "sar me dard": "headache",
    "sar ghoom raha": "dizziness",
    "chakkar": "dizziness",
    "chakkar aana": "dizziness",
    "behosh": "loss_of_consciousness",
    
    # Respiratory & Cold
    "khansi": "cough",
    "khansi aa rahi": "cough",
    "balgam": "phlegm",
    "gala kharab": "sore_throat",
    "gale me dard": "throat_pain",
    "saans lene me dushwari": "breathlessness",
    "saans phoolna": "breathlessness",
    "naak behna": "runny_nose",
    "nazla": "common_cold",
    "zukam": "common_cold",
    
    # Systemic & Fevers
    "bukhar": "fever",
    "tez bukhar": "high_fever",
    "halka bukhar": "mild_fever",
    "thand lagna": "chills",
    "kanpkapi": "shivering",
    "thakawat": "fatigue",
    "kamzori": "weakness",
    "jism me dard": "body_ache",
    "badan toot raha": "body_ache",
    
    # Gastrointestinal
    "pait me dard": "stomach_pain",
    "pet me dard": "stomach_pain",
    "ulti": "vomiting",
    "matli": "nausea",
    "dast": "diarrhea",
    "loos motion": "diarrhea",
    "qabz": "constipation",
    "seene me jalan": "acidity",
    "khatti dakar": "acid_reflux",
    
    # Musculoskeletal
    "joron me dard": "joint_pain",
    "kamar me dard": "back_pain",
    "gardan me dard": "neck_pain",
    
    # Skin
    "kharish": "itching",
    "surkhi": "skin_rash",
    "daane": "skin_eruption",
    
    # Urinary
    "peshab me jalan": "burning_micturition",
    "peshab me dard": "painful_urination"
}

# Negation prefix and suffix triggers in English and Roman Urdu
NEGATION_PATTERNS = [
    r"\b(no|not|denies|denied|without|free of|neither|nor)\s+([a-z\s_]+)",
    r"\b([a-z\s_]+)\s+(nahi hai|nahi|nhi|nhe|na hai)\b"
]

UNCERTAINTY_PATTERNS = [
    r"\b(maybe|perhaps|possible|possibly|not sure|uncertain|shayed|lagta hai|ho sakta hai)\b"
]

def extract_and_normalize_symptoms(text: str) -> Dict[str, Any]:
    """
    Parses user input, applies Roman Urdu normalization, detects negations and contradictions,
    and returns structured symptom facts and a clean query string for TF-IDF feature extraction.
    """
    normalized_text = text.lower()
    
    # 1. Check for Roman Urdu transliterations and normalize
    for urdu_phrase, standard_term in ROMAN_URDU_LEXICON.items():
        pattern = r"\b" + re.escape(urdu_phrase) + r"\b"
        normalized_text = re.sub(pattern, standard_term, normalized_text)

    # 2. Extract negated symptoms
    negated_symptoms = set()
    # English negations: e.g., "no fever", "without headache"
    for match in re.finditer(r"\b(no|not|without|denies)\s+([a-z_]+)", normalized_text):
        symptom = match.group(2).strip()
        negated_symptoms.add(symptom)

    # Urdu negations: e.g., "fever nahi hai"
    for match in re.finditer(r"\b([a-z_]+)\s+(nahi|nhi|nahi hai)\b", normalized_text):
        symptom = match.group(1).strip()
        negated_symptoms.add(symptom)

    # 3. Detect uncertainty
    has_uncertainty = bool(re.search(r"\b(maybe|perhaps|shayed|not sure|lagta hai)\b", normalized_text))

    # 4. Construct clean tokens for vectorizer, removing negated phrases
    # Tokenize words
    words = re.findall(r"\b[a-z_]+\b", normalized_text)
    
    positive_tokens = []
    i = 0
    while i < len(words):
        w = words[i]
        # Skip negation words and the immediate symptom after it
        if w in ["no", "not", "without", "denies", "nahi", "nhi"] and i + 1 < len(words):
            i += 2
            continue
        elif w in ["no", "not", "without", "denies", "nahi", "nhi"]:
            i += 1
            continue
        elif w in negated_symptoms:
            i += 1
            continue
        else:
            positive_tokens.append(w)
            i += 1

    clean_query = " ".join(positive_tokens)

    # Check for contradictions (e.g. fever explicitly affirmed and explicitly negated)
    contradictions = []
    for neg in negated_symptoms:
        if neg in positive_tokens:
            contradictions.append(f"Conflict detected for symptom: {neg}")

    return {
        "original_text": text,
        "clean_query": clean_query,
        "negated_symptoms": list(negated_symptoms),
        "positive_tokens": positive_tokens,
        "has_uncertainty": has_uncertainty,
        "contradictions": contradictions
    }


def contains_roman_urdu(text: str) -> bool:
    lowered = text.lower()
    return any(
        re.search(r"\b" + re.escape(phrase) + r"\b", lowered)
        for phrase in ROMAN_URDU_LEXICON
    )
