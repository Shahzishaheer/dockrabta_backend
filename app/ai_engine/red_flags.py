import re
from typing import List, Tuple

# Clinically reviewed critical red flag patterns requiring immediate urgent / emergency escalation
RED_FLAG_PATTERNS = [
    (
        r"\b(chest pain|pain in (my )?chest|chhati (me|main) dard|seene (me|main) dard)\b",
        "Chest pain may require urgent medical evaluation. Call Rescue 1122 if severe or sudden."
    ),
    # Cardiac / Acute Coronary Syndrome
    (
        r"(crushing|severe|radiating|pressure)\s+(chest\s+pain|pain\s+in\s+chest|chhati\s+me\s+dard)",
        "Severe/crushing chest pain may indicate acute myocardial infarction or cardiac emergency."
    ),
    (
        r"(chest\s+pain|chhati\s+me\s+dard).*(left\s+arm|jaw|neck|shoulder|shortness\s+of\s+breath|sweating|diaphoresis)",
        "Chest pain radiating to arm, jaw, neck, or accompanied by sweating/shortness of breath."
    ),
    # Stroke / Acute Neurological Deficits (FAST)
    (
        r"(facial\s+droop|face\s+drooping|arm\s+weakness|slurred\s+speech|sudden\s+numbness|loss\s+of\s+speech)",
        "Sudden neurological deficit (facial droop, arm weakness, slurred speech) indicates possible stroke."
    ),
    (
        r"(thunderclap|worst\s+headache\s+of\s+life|sudden\s+severe\s+headache).*(stiff\s+neck|vomiting|confusion)",
        "Sudden onset severe headache with neck stiffness suggests possible subarachnoid hemorrhage."
    ),
    # Acute Respiratory Failure
    (
        r"(cannot\s+breathe|unable\s+to\s+speak|turning\s+blue|cyanosis|gasping\s+for\s+air|dam\s+ghut\s+raha|breathing\s+difficulty|difficulty\s+breathing|saans\s+(nahi|nahin)\s+aa\s+rahi)",
        "Severe acute respiratory distress or cyanosis requires immediate supplemental oxygen/intubation."
    ),
    (
        r"\b(unconscious|unresponsive|behosh|hosh\s+nahi)\b",
        "Unconsciousness or unresponsiveness requires immediate emergency evaluation."
    ),
    # Severe Hemorrhage / Trauma
    (
        r"(coughing\s+blood|vomiting\s+blood|hemoptysis|hematemesis|uncontrolled\s+bleeding)",
        "Active severe gastrointestinal or pulmonary hemorrhage."
    ),
    # Severe Anaphylaxis
    (
        r"(throat\s+swelling|swelling\s+in\s+throat|tongue\s+swelling).*(breathing\s+difficulty|rash)",
        "Signs of acute anaphylaxis with airway compromise."
    ),
    # Psychiatric Emergency
    (
        r"(want\s+to\s+die|suicide|kill\s+myself|self\s+harm|suicidal)",
        "Immediate crisis intervention required for active self-harm or suicidal ideation."
    )
]

def check_emergency_red_flags(text: str) -> Tuple[bool, List[str]]:
    """
    Evaluates raw text against critical emergency red flag criteria.
    Returns (is_emergency_triggered, list_of_reasons).
    """
    clean_text = text.lower().strip()
    triggered_reasons = []

    for pattern, rationale in RED_FLAG_PATTERNS:
        for match in re.finditer(pattern, clean_text, re.IGNORECASE):
            preceding = clean_text[max(0, match.start() - 30):match.start()]
            preceding = re.split(
                r"[,;]|\b(?:and|or|but|however|lekin|magar)\b",
                preceding,
            )[-1]
            following = clean_text[match.end():match.end() + 24]
            negated_before = re.search(
                r"\b(?:no|not|don't|do not|without|denies|nahi|nhi)\s+(?:\w+\s+){0,2}$",
                preceding,
            )
            negated_after = re.match(r"\s*(?:nahi|nhi|not)\b", following)
            if negated_before or negated_after:
                continue
            triggered_reasons.append(rationale)
            break

    is_emergency = len(triggered_reasons) > 0
    return is_emergency, triggered_reasons
