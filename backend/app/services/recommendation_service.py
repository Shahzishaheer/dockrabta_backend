import json
import logging
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from backend.app.ai_engine.model_clients import SPECIALTY_ALIASES

logger = logging.getLogger("qmedai.recommendations")

# 1-to-1 Mapping between 43 Model Classes and disease_list_ids (1 to 43)
DISEASE_CLASSES_43 = [
    "(Vertigo) Paroymsal  Positional Vertigo",  # 1
    "Acne",                                    # 2
    "Aids",                                    # 3
    "Alcoholic Hepatitis",                     # 4
    "Allergy",                                 # 5
    "Arthritis",                               # 6
    "Bronchial Asthma",                        # 7
    "Cervical Spondylosis",                    # 8
    "Chicken Pox",                             # 9
    "Chronic Cholestasis",                     # 10
    "Common Cold",                             # 11
    "Dengue",                                  # 12
    "Diabetes",                                # 13
    "Dimorphic Hemmorhoids(Piles)",            # 14
    "Drug Reaction",                           # 15
    "Fungal Infection",                        # 16
    "Gastroenteritis",                         # 17
    "Gastroesophageal Reflux Disease",         # 18
    "Gerd",                                    # 19
    "Heart Attack",                            # 20
    "Hepatitis A",                             # 21
    "Hepatitis B",                             # 22
    "Hepatitis C",                             # 23
    "Hepatitis D",                             # 24
    "Hepatitis E",                             # 25
    "Hypertension",                            # 26
    "Hyperthyroidism",                         # 27
    "Hypoglycemia",                            # 28
    "Hypothyroidism",                          # 29
    "Impetigo",                                # 30
    "Jaundice",                                # 31
    "Malaria",                                 # 32
    "Migraine",                                # 33
    "Osteoarthritis",                          # 34
    "Paralysis (Brain Hemorrhage)",            # 35
    "Peptic Ulcer Disease",                    # 36
    "Pneumonia",                               # 37
    "Psoriasis",                               # 38
    "Tuberculosis",                            # 39
    "Typhoid",                                 # 40
    "Urinary Tract Infection",                 # 41
    "Varicose Veins",                          # 42
    "other",                                   # 43
]

CLASS_NAME_TO_ID: Dict[str, int] = {
    c.lower(): idx + 1 for idx, c in enumerate(DISEASE_CLASSES_43)
}

# Common clinical synonyms and abbreviations
SYNONYMS_TO_ID: Dict[str, int] = {
    "uti": 41,
    "urinary infection": 41,
    "kidney infection": 41,
    "bladder infection": 41,
    "flu": 11,
    "rhinitis": 11,
    "cold": 11,
    "headache": 33,
    "vascular headache": 33,
    "high blood pressure": 26,
    "bp": 26,
    "myocardial infarction": 20,
    "cardiac arrest": 20,
    "chest pain": 20,
    "angina": 20,
    "asthma": 7,
    "tb": 39,
    "sugar": 13,
    "diabetic": 13,
    "h. pylori": 36,
    "acid peptic": 36,
    "gastric ulcer": 36,
    "acid reflux": 19,
    "heartburn": 19,
    "piles": 14,
    "hemorrhoids": 14,
    "eczema": 2,
    "pimples": 2,
    "ringworm": 16,
    "dermatitis": 2,
    "stroke": 35,
    "brain hemorrhage": 35,
    "vertigo": 1,
    "hiv": 3,
}

# 28 Supported Pakistani Cities with common abbreviations & aliases
CITY_ALIASES: Dict[str, str] = {
    "isb": "Islamabad",
    "islamabad": "Islamabad",
    "pindi": "Rawalpindi",
    "rawalpindi": "Rawalpindi",
    "khi": "Karachi",
    "karachi": "Karachi",
    "lhr": "Lahore",
    "lahore": "Lahore",
    "psh": "Peshawar",
    "peshawar": "Peshawar",
    "quetta": "Quetta",
    "multan": "Multan",
    "fsd": "Faisalabad",
    "faisalabad": "Faisalabad",
    "gujranwala": "Gujranwala",
    "gujrat": "Gujrat",
    "hyd": "Hyderabad",
    "hyderabad": "Hyderabad",
    "abbottabad": "Abbottabad",
    "atd": "Abbottabad",
    "swat": "Swat",
    "mardan": "Mardan",
    "bahawalpur": "Bahawalpur",
    "sargodha": "Sargodha",
    "swabi": "Swabi",
    "nowshehra": "Nowshera",
    "nowshera": "Nowshera",
    "taxila": "Taxila",
    "wah": "Wah Cantt",
    "wah cantt": "Wah Cantt",
    "jhelum": "Jhelum",
    "kasur": "Kasur",
    "jhang": "Jhang",
    "dadu": "Dadu",
    "wazirabad": "Wazirabad",
    "mandi bahauddin": "Mandi Bahauddin",
    "rahim yar khan": "Rahim Yar Khan",
    "ryk": "Rahim Yar Khan",
    "pakpattan": "Pakpattan",
}

# Comprehensive Specialty Directory & Natural Language Knowledge Base
SPECIALTY_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "cardiology",
        "name": "Cardiology (Heart Specialist)",
        "dataset_specialty": "Emergency Department / Cardiologist",
        "urdu_title": "دل کا ڈاکٹر / Dil Ka Doctor",
        "icon": "HeartPulse",
        "summary": "Specialists diagnosing and managing cardiovascular conditions, hypertension, coronary artery disease, and heart rhythm disorders.",
        "common_symptoms": ["Chest pain", "Shortness of breath", "Heart palpitations", "High blood pressure", "Dizziness on exertion"],
        "conditions_treated": ["Chest Pain & Angina", "Hypertension", "Arrhythmia", "Heart Attack Recovery", "Coronary Artery Disease"],
        "keywords": ["heart", "cardio", "dil", "cardiac", "chest pain", "angina", "palpitation", "blood pressure", "hypertension", "bp", "myocardial", "heart specialist", "dil ka doctor", "cardiologist", "coronary", "heart attack"]
    },
    {
        "id": "orthopedics",
        "name": "Orthopedics (Bone & Joint Specialist)",
        "dataset_specialty": "Orthopedic Specialist",
        "urdu_title": "ہڈیوں اور جوڑوں کے ماہر / Haddi Ka Doctor",
        "icon": "Bone",
        "summary": "Surgeons and physicians specializing in bone fractures, spinal disorders, arthritis, joint replacements, and sports injuries.",
        "common_symptoms": ["Joint pain", "Bone fractures", "Back and neck pain", "Knee stiffness", "Difficulty walking"],
        "conditions_treated": ["Bone Fractures", "Osteoarthritis", "Back & Spine Disorders", "Joint Replacement", "Ligament Tears"],
        "keywords": ["bone", "ortho", "orthopedic", "haddi", "fracture", "joint", "spine", "arthritis", "knee", "back pain", "haddi ka doctor", "bone doctor", "surgeon", "ligament", "jod", "kamar dard"]
    },
    {
        "id": "dermatology",
        "name": "Dermatology (Skin, Hair & Nail Specialist)",
        "dataset_specialty": "Dermatologist",
        "urdu_title": "جلد کے ماہر / Jild Ka Doctor",
        "icon": "Sparkles",
        "summary": "Experts in skin diseases, acne, eczema, psoriasis, fungal skin infections, hair loss, and cosmetic dermatology.",
        "common_symptoms": ["Skin rash", "Severe acne", "Itching", "Hair loss", "Fungal patches", "Skin discoloration"],
        "conditions_treated": ["Acne & Scarring", "Fungal Infection", "Psoriasis", "Eczema & Dermatitis", "Hair & Scalp Disorders"],
        "keywords": ["skin", "derma", "dermatologist", "jild", "acne", "pimples", "rash", "itching", "khujli", "fungal", "hair fall", "dandruff", "psoriasis", "skin doctor", "jild ka doctor", "daag"]
    },
    {
        "id": "neurology",
        "name": "Neurology (Brain & Nerve Specialist)",
        "dataset_specialty": "Emergency Stroke Team / Neurologist",
        "urdu_title": "دماغ اور اعصاب کے ماہر / Dimagh Ka Doctor",
        "icon": "Brain",
        "summary": "Specialists treating neurological conditions, chronic migraines, acute stroke, epilepsy, nerve numbness, and paralysis.",
        "common_symptoms": ["Severe migraine", "Dizziness or vertigo", "Facial numbness", "Seizures", "Weakness on one side of body"],
        "conditions_treated": ["Acute Stroke", "Migraine", "Paralysis (Brain Hemorrhage)", "Epilepsy", "Neuropathy & Nerve Disorders"],
        "keywords": ["brain", "neuro", "neurologist", "dimagh", "sar dard", "headache", "migraine", "stroke", "paralysis", "falij", "seizure", "epilepsy", "nerves", "chakkar", "vertigo", "dimagh ka doctor"]
    },
    {
        "id": "gastroenterology",
        "name": "Gastroenterology (Stomach & Digestive Specialist)",
        "dataset_specialty": "Gastroenterologist",
        "urdu_title": "معدہ اور آنتوں کے ماہر / Maida Aur Pait Ka Doctor",
        "icon": "Activity",
        "summary": "Physicians managing digestive health, acid reflux, peptic ulcers, IBS, chronic diarrhea, and abdominal distress.",
        "common_symptoms": ["Stomach burning", "Acid reflux", "Abdominal pain", "Bloating", "Chronic constipation or diarrhea"],
        "conditions_treated": ["Acid Reflux (GERD)", "Peptic Ulcer Disease", "Gastroenteritis", "Irritable Bowel Syndrome", "Gastritis"],
        "keywords": ["stomach", "gastro", "gastroenterologist", "maida", "pait", "acid", "heartburn", "ulcer", "indigestion", "bloating", "gerd", "diarrhea", "constipation", "pait ka doctor", "maida ka doctor", "qabz"]
    },
    {
        "id": "pulmonology",
        "name": "Pulmonology (Lungs & Respiratory Specialist)",
        "dataset_specialty": "Pulmonologist",
        "urdu_title": "پھیپھڑوں اور سانس کے ماہر / Saans Ka Doctor",
        "icon": "Wind",
        "summary": "Doctors focusing on respiratory disorders, bronchial asthma, COPD, pneumonia, chronic cough, and breathing difficulty.",
        "common_symptoms": ["Persistent cough", "Wheezing", "Shortness of breath", "Chest tightness", "Phlegm with blood"],
        "conditions_treated": ["Bronchial Asthma", "COPD", "Pneumonia", "Tuberculosis", "Chronic Bronchitis"],
        "keywords": ["lung", "pulmo", "pulmonologist", "saans", "damah", "asthma", "cough", "khansi", "pneumonia", "breathing", "tb", "tuberculosis", "saans ka doctor", "chest doctor"]
    },
    {
        "id": "hepatology",
        "name": "Hepatology (Liver & Gallbladder Specialist)",
        "dataset_specialty": "Hepatologist",
        "urdu_title": "جگر کے امراض کے ماہر / Jigar Ka Doctor",
        "icon": "ShieldPlus",
        "summary": "Experts diagnosing and managing liver diseases, Hepatitis B/C, fatty liver, jaundice, and cirrhosis.",
        "common_symptoms": ["Yellowing of eyes/skin (Jaundice)", "Dark urine", "Right upper stomach pain", "Unexplained fatigue", "Abdominal swelling"],
        "conditions_treated": ["Hepatitis A, B, C, D, E", "Jaundice", "Liver Cirrhosis", "Fatty Liver Disease", "Chronic Cholestasis"],
        "keywords": ["liver", "hepato", "hepatologist", "jigar", "hepatitis", "jaundice", "piliya", "fatty liver", "cirrhosis", "jigar ka doctor", "kaala yarqaan", "yarqaan"]
    },
    {
        "id": "allergy_immunology",
        "name": "Allergy & Immunology (Allergist)",
        "dataset_specialty": "Allergist / Immunologist",
        "urdu_title": "الرجی کے ماہر / Allergy Specialist",
        "icon": "ShieldAlert",
        "summary": "Specialists treating environmental allergies, allergic rhinitis, food allergies, drug reactions, and immune deficiencies.",
        "common_symptoms": ["Frequent sneezing", "Watery eyes", "Nasal congestion", "Skin hives", "Food allergy reactions"],
        "conditions_treated": ["Allergic Rhinitis", "Allergy", "Drug Reaction", "Urticaria (Hives)", "Immunodeficiency"],
        "keywords": ["allergy", "allergist", "immunologist", "chheenk", "sneezing", "pollen", "dust", "rhinitis", "itching eyes", "hives", "food allergy"]
    },
    {
        "id": "endocrinology",
        "name": "Endocrinology (Diabetes & Hormone Specialist)",
        "dataset_specialty": "Endocrinologist",
        "urdu_title": "شوگر اور ہارمونز کے ماہر / Sugar Ka Doctor",
        "icon": "Flame",
        "summary": "Physicians managing diabetes mellitus, thyroid disorders, hormonal imbalances, and metabolic conditions.",
        "common_symptoms": ["Excessive thirst", "Frequent urination", "Unexplained weight loss or gain", "Extreme fatigue", "Thyroid swelling"],
        "conditions_treated": ["Diabetes (Type 1 & 2)", "Hypothyroidism", "Hyperthyroidism", "Hypoglycemia", "Metabolic Syndrome"],
        "keywords": ["diabetes", "sugar", "endo", "endocrinologist", "thyroid", "hormone", "insulin", "weight", "sugar ka doctor", "thyroid doctor", "diabetic"]
    },
    {
        "id": "ent",
        "name": "ENT (Ear, Nose & Throat Specialist)",
        "dataset_specialty": "ENT Specialist",
        "urdu_title": "کان، ناک اور گلے کے ماہر / Kaan Naak Galay Ka Doctor",
        "icon": "Ear",
        "summary": "Otolaryngologists treating hearing loss, ear infections, chronic sinusitis, tonsillitis, and vocal cord disorders.",
        "common_symptoms": ["Earache or discharge", "Nasal blockage", "Sore throat", "Tonsil pain", "Loss of smell or hearing"],
        "conditions_treated": ["Sinusitis", "Tonsillitis", "Ear Infections", "Deviated Septum (DNS)", "Vertigo & Balance Disorders"],
        "keywords": ["ent", "ear", "nose", "throat", "kaan", "naak", "gala", "sinus", "tonsils", "hearing", "sore throat", "kaan ka doctor", "gala doctor"]
    },
    {
        "id": "rheumatology",
        "name": "Rheumatology (Joint & Autoimmune Specialist)",
        "dataset_specialty": "Rheumatologist",
        "urdu_title": "جوڑوں کے درد اور گٹھیا کے ماہر / Gathiya Ka Doctor",
        "icon": "HandMetal",
        "summary": "Specialists focusing on inflammatory arthritis, rheumatoid arthritis, lupus, gout, and systemic autoimmune diseases.",
        "common_symptoms": ["Morning joint stiffness", "Swollen tender joints", "Chronic body aches", "Unexplained fever with joint pain"],
        "conditions_treated": ["Arthritis", "Rheumatoid Arthritis", "Ankylosing Spondylitis", "Gout", "Lupus (SLE)"],
        "keywords": ["rheuma", "rheumatologist", "gathiya", "arthritis", "joint swelling", "stiffness", "lupus", "uric acid", "gout", "jodon ka dard"]
    },
    {
        "id": "vascular_surgery",
        "name": "Vascular Surgery (Blood Vessel Specialist)",
        "dataset_specialty": "Vascular Surgeon",
        "urdu_title": "خون کی نالیوں کے سرجن / Raghon Ke Doctor",
        "icon": "GitFork",
        "summary": "Surgeons treating venous disorders, varicose veins, deep vein thrombosis, and arterial blockages.",
        "common_symptoms": ["Visible enlarged leg veins", "Leg swelling or heaviness", "Non-healing leg ulcers", "Calf pain when walking"],
        "conditions_treated": ["Varicose Veins", "Deep Vein Thrombosis (DVT)", "Peripheral Artery Disease", "Vascular Malformations"],
        "keywords": ["vascular", "vein", "artery", "varicose", "raghon", "dvt", "blood vessel", "leg swelling", "vascular surgeon", "varicose veins"]
    },
    {
        "id": "infectious_disease",
        "name": "Infectious Disease Specialist",
        "dataset_specialty": "Infectious Disease Specialist / HIV Specialist",
        "urdu_title": "وبائی اور متعدی امراض کے ماہر / Bukhar Aur Infection Ka Doctor",
        "icon": "Biohazard",
        "summary": "Consultants managing tropical fevers, dengue, typhoid, malaria, complex bacterial and viral infections, and HIV/AIDS.",
        "common_symptoms": ["High persistent fever", "Chills and shivering", "Body rash with fever", "Chronic recurrent infection"],
        "conditions_treated": ["Dengue", "Malaria", "Typhoid", "Aids", "Chicken Pox", "Complex Viral Fevers"],
        "keywords": ["infection", "fever", "bukhar", "dengue", "malaria", "typhoid", "hiv", "viral", "infectious disease", "chikungunya", "sepsis"]
    },
    {
        "id": "general_physician",
        "name": "General Physician (Internal Medicine & Family Care)",
        "dataset_specialty": "General Physician",
        "urdu_title": "ماہر امراض باطن / General Doctor",
        "icon": "Stethoscope",
        "summary": "Primary care physicians managing routine health concerns, child fever, common colds, flu, and overall medical wellness.",
        "common_symptoms": ["General body weakness", "Common cold and flu", "Mild fever", "Routine health screening", "Child fever or illness"],
        "conditions_treated": ["Common Cold", "Flu", "General Medical Checkup", "Pediatric Consultations", "Hypertension Screening"],
        "keywords": ["physician", "general", "doctor", "family doctor", "child", "bachon", "pediatric", "baby", "general physician", "medical specialist", "general checkup", "doctor near me", "fever", "aankh", "eye", "kidney", "gurda", "aurat", "female"]
    },
    {
        "id": "general_surgery",
        "name": "General Surgery (Consultant Surgeon)",
        "dataset_specialty": "General Surgeon",
        "urdu_title": "جنرل سرجن / General Surgeon",
        "icon": "Scissors",
        "summary": "Surgical specialists performing abdominal surgery, hernia repair, appendectomy, piles surgery, and wound management.",
        "common_symptoms": ["Severe acute stomach pain", "Groin bulge (hernia)", "Rectal bleeding (piles)", "Surgical wound complications"],
        "conditions_treated": ["Dimorphic Hemmorhoids(Piles)", "Appendicitis", "Hernia Repair", "Gallbladder Stones", "Abdominal Surgery"],
        "keywords": ["surgeon", "surgery", "operation", "piles", "bawasir", "hernia", "appendix", "general surgeon", "operative", "cheera"]
    }
]

class DoctorRecommendationService:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(DoctorRecommendationService, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.metadata: Dict[str, Any] = {}
        self.doctors: List[Dict[str, Any]] = []
        self.doctors_by_id: Dict[str, Dict[str, Any]] = {}
        self.doctors_by_disease_id: Dict[int, List[Dict[str, Any]]] = {i: [] for i in range(1, 44)}
        self.unique_cities: List[str] = []
        self.unique_specialties: List[str] = []
        self.is_loaded = False
        self.source_path: Optional[str] = None

        self._load_data()
        self._initialized = True

    def _resolve_json_path(self) -> Optional[Path]:
        """Resolves absolute path to qmed_doctors_recommendations.json from project root."""
        possible_roots = [
            Path(__file__).resolve().parent.parent.parent.parent,
            Path(__file__).resolve().parent.parent.parent,
            Path.cwd(),
        ]

        for root in possible_roots:
            candidate = root / "qmed_doctors_recommendations.json"
            if candidate.exists() and candidate.is_file():
                return candidate.resolve()

        return None

    def _load_data(self):
        path = self._resolve_json_path()
        if not path:
            logger.error("qmed_doctors_recommendations.json not found in any search path.")
            return

        try:
            self.source_path = str(path)
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, dict) or "doctors" not in data:
                logger.error(f"Invalid JSON schema in {path}. Expected top-level dict with 'doctors' key.")
                return

            self.metadata = data.get("metadata", {})
            self.doctors = data.get("doctors", [])

            # Indexing
            cities_set = set()
            specs_set = set()

            for doc in self.doctors:
                qid = doc.get("qmed_id")
                if qid:
                    self.doctors_by_id[qid] = doc

                city = doc.get("city")
                if city:
                    cities_set.add(city.strip())

                spec = doc.get("primary_specialty")
                if spec:
                    specs_set.add(spec.strip())

                d_ids = doc.get("disease_list_ids", [])
                for did in d_ids:
                    if isinstance(did, int) and 1 <= did <= 43:
                        self.doctors_by_disease_id[did].append(doc)

            self.unique_cities = sorted(list(cities_set))
            self.unique_specialties = sorted(list(specs_set))
            self.is_loaded = True
            logger.info(
                f"Successfully loaded {len(self.doctors)} doctors across {len(self.unique_cities)} cities "
                f"and {len(self.unique_specialties)} specialties from {path}"
            )

        except Exception as e:
            logger.exception(f"Failed to load and index qmed_doctors_recommendations.json: {e}")

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "is_loaded": self.is_loaded,
            "source_path": self.source_path,
            "total_doctors": len(self.doctors),
            "total_cities": len(self.unique_cities),
            "total_specialties": len(self.unique_specialties),
            "metadata": self.metadata,
        }

    def get_filter_options(self) -> Dict[str, Any]:
        """Returns all valid filter values derived directly from the source JSON."""
        return {
            "cities": self.unique_cities,
            "specialties": self.unique_specialties,
            "disease_categories": [
                {"id": idx + 1, "name": name}
                for idx, name in enumerate(DISEASE_CLASSES_43)
            ],
            "consultation_modes": [
                "In-Person Clinic Visit",
                "Video Consultation"
            ],
            "fee_tiers": ["Budget", "Standard", "Premium"],
            "total_doctors_count": len(self.doctors)
        }

    def get_doctor_by_id(self, qmed_id: str) -> Optional[Dict[str, Any]]:
        return self.doctors_by_id.get(qmed_id)

    def resolve_condition_to_disease_id(self, condition: str) -> Optional[int]:
        """Resolves condition name or synonym to a 1-based disease_id (1 to 43)."""
        if not condition:
            return None
        c_clean = condition.strip().lower()

        # Direct exact match
        if c_clean in CLASS_NAME_TO_ID:
            return CLASS_NAME_TO_ID[c_clean]

        # Synonym exact match
        if c_clean in SYNONYMS_TO_ID:
            return SYNONYMS_TO_ID[c_clean]

        # Substring search in classes
        for name, did in CLASS_NAME_TO_ID.items():
            if c_clean in name or name in c_clean:
                return did

        # Substring search in synonyms
        for syn, did in SYNONYMS_TO_ID.items():
            if syn in c_clean or c_clean in syn:
                return did

        return None

    def recommend_doctors(
        self,
        condition: Optional[str] = None,
        disease_id: Optional[int] = None,
        specialty: Optional[str] = None,
        city: Optional[str] = None,
        mode: Optional[str] = None,
        min_rating: Optional[float] = None,
        max_fee: Optional[float] = None,
        search: Optional[str] = None,
        sort_by: str = "score",
        page: int = 1,
        page_size: int = 12,
    ) -> Dict[str, Any]:
        """
        Intelligently filters, scores, and ranks doctors from qmed_doctors_recommendations.json.
        Preserves all 31 original fields with zero synthetic data.
        """
        if not self.is_loaded:
            return {
                "total": 0,
                "page": page,
                "page_size": page_size,
                "total_pages": 0,
                "matched_disease": None,
                "matched_disease_id": None,
                "doctors": [],
            }

        matched_disease_id = disease_id
        matched_disease_name = None

        if matched_disease_id is None and condition:
            matched_disease_id = self.resolve_condition_to_disease_id(condition)

        if matched_disease_id and 1 <= matched_disease_id <= 43:
            matched_disease_name = DISEASE_CLASSES_43[matched_disease_id - 1]

        # 1. Base candidate set selection
        if matched_disease_id and matched_disease_id in self.doctors_by_disease_id:
            candidate_list = list(self.doctors_by_disease_id[matched_disease_id])
        else:
            # If no condition specified or unrecognized condition, start from all doctors
            candidate_list = list(self.doctors)

        # 2. Apply Filters
        filtered: List[Dict[str, Any]] = []

        city_lower = city.strip().lower() if city else None
        specialty_lower = specialty.strip().lower() if specialty else None
        mode_lower = mode.strip().lower() if mode else None
        search_lower = search.strip().lower() if search else None

        for doc in candidate_list:
            # City filter
            if city_lower:
                doc_city = doc.get("city", "").lower()
                if city_lower not in doc_city:
                    continue

            # Specialty filter
            if specialty_lower:
                primary = doc.get("primary_specialty", "").lower()
                all_specs = [s.lower() for s in doc.get("all_specialties", [])]
                aliases = SPECIALTY_ALIASES.get(specialty, ())
                terms = (specialty_lower, *(alias.lower() for alias in aliases))
                if not any(
                    term in primary or any(term in item for item in all_specs)
                    for term in terms
                ):
                    continue

            # Consultation Mode filter
            if mode_lower:
                modes = [m.lower() for m in doc.get("consultation_modes", [])]
                if not any(mode_lower in m for m in modes):
                    continue

            # Minimum Rating filter
            if min_rating is not None:
                rating = doc.get("rating_out_of_5")
                if rating is None or rating < min_rating:
                    continue

            # Maximum Fee filter
            if max_fee is not None:
                fee = doc.get("fee_pkr")
                if fee is None or fee > max_fee:
                    continue

            # Free-text Search
            if search_lower:
                name = doc.get("doctor_name", "").lower()
                clinic = doc.get("primary_hospital_or_clinic", "").lower()
                qual = doc.get("qualification", "").lower()
                conds = " ".join(doc.get("conditions_treated", [])).lower()
                if (
                    search_lower not in name
                    and search_lower not in clinic
                    and search_lower not in qual
                    and search_lower not in conds
                ):
                    continue

            filtered.append(doc)

        # 3. Sort Results
        # Default: qmed_recommendation_score descending, secondary rating_out_of_5 descending
        if sort_by == "rating":
            filtered.sort(key=lambda d: (d.get("rating_out_of_5", 0), d.get("reviews_count", 0)), reverse=True)
        elif sort_by == "fee_low":
            filtered.sort(key=lambda d: d.get("fee_pkr", 999999))
        elif sort_by == "fee_high":
            filtered.sort(key=lambda d: d.get("fee_pkr", 0), reverse=True)
        elif sort_by == "experience":
            filtered.sort(key=lambda d: d.get("experience_years", 0), reverse=True)
        else:  # 'score' or default
            filtered.sort(
                key=lambda d: (
                    d.get("qmed_recommendation_score", 0),
                    d.get("rating_out_of_5", 0),
                    d.get("reviews_count", 0)
                ),
                reverse=True
            )

        # 4. Pagination
        total = len(filtered)
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        current_page = max(1, min(page, total_pages)) if total_pages > 0 else 1
        start_idx = (current_page - 1) * page_size
        end_idx = start_idx + page_size
        paginated_docs = filtered[start_idx:end_idx]

        return {
            "total": total,
            "page": current_page,
            "page_size": page_size,
            "total_pages": total_pages,
            "matched_disease": matched_disease_name,
            "matched_disease_id": matched_disease_id,
            "doctors": paginated_docs,
        }

    def parse_natural_language_query(self, query: str) -> Dict[str, Any]:
        """
        Intelligently understands natural-language patient queries, common terminology,
        Pakistani Roman Urdu phrases, requested medical specialties, and cities.
        Assists with doctor search understanding, NOT disease diagnosis.
        """
        if not query:
            return {
                "original_query": "",
                "matched_specialty": None,
                "matched_specialty_display": None,
                "matched_city": None,
                "matched_mode": None,
                "matched_fee_preference": None,
                "sort_preference": None,
                "extracted_doctor_name": None,
                "confidence_score": 0.0,
                "explanation": "No query provided. Showing verified specialists across Pakistan."
            }

        q_lower = query.strip().lower()

        # 1. City extraction
        matched_city = None
        for alias, canonical_city in CITY_ALIASES.items():
            pattern = r'\b' + re.escape(alias) + r'\b'
            if re.search(pattern, q_lower):
                matched_city = canonical_city
                break

        # 2. Consultation Mode extraction
        matched_mode = None
        if any(k in q_lower for k in ["online", "video", "telehealth", "telemedicine", "remote", "virtual", "call"]):
            matched_mode = "Video Consultation"
        elif any(k in q_lower for k in ["clinic", "in person", "in-person", "hospital", "walk in", "visit"]):
            matched_mode = "In-Person Clinic Visit"

        # 3. Fee & rating preference extraction
        fee_pref = None
        sort_override = None
        if any(k in q_lower for k in ["cheap", "budget", "affordable", "low fee", "sasta", "kam fees"]):
            fee_pref = "Budget"
            sort_override = "fee_low"
        elif any(k in q_lower for k in ["best", "top", "highest rated", "expert", "behtareen", "leading"]):
            sort_override = "rating"
        elif any(k in q_lower for k in ["experienced", "senior", "tajurba"]):
            sort_override = "experience"

        # 4. Doctor Name extraction
        doctor_name = None
        dr_match = re.search(r'\b(?:dr\.?|doctor|prof\.?|assoc\.?\s+prof\.?)\s+([a-zA-Z\s]{3,25})\b', q_lower)
        if dr_match:
            cand_name = dr_match.group(1).strip()
            stop_words = {"for", "in", "near", "who", "specialist", "skin", "bone", "heart", "child", "brain", "teeth", "stomach", "eye"}
            if not any(w in cand_name.split() for w in stop_words):
                doctor_name = cand_name

        # 5. Specialty Matching with Scoring
        best_spec = None
        best_score = 0
        best_spec_display = None
        all_matches = []

        for item in SPECIALTY_CATALOG:
            score = 0
            for kw in item["keywords"]:
                if kw in q_lower:
                    score += max(len(kw.split()) * 2, 2)

            for sym in item["common_symptoms"]:
                if sym.lower() in q_lower:
                    score += 3

            for cond in item["conditions_treated"]:
                if cond.lower() in q_lower:
                    score += 4

            if score > 0:
                all_matches.append({
                    "specialty": item["dataset_specialty"],
                    "display": item["name"],
                    "score": score
                })

            if score > best_score:
                best_score = score
                best_spec = item["dataset_specialty"]
                best_spec_display = item["name"]

        # 6. Fallback mapping
        if not best_spec:
            did = self.resolve_condition_to_disease_id(q_lower)
            if did and did in self.doctors_by_disease_id:
                sample_docs = self.doctors_by_disease_id[did]
                if sample_docs:
                    best_spec = sample_docs[0].get("primary_specialty")
                    best_spec_display = f"{best_spec} Specialist"
                    best_score = 2

        # Explanation generation
        explanation_parts = []
        if best_spec_display:
            explanation_parts.append(f"Mapped to: {best_spec_display}")
        if matched_city:
            explanation_parts.append(f"Location: {matched_city}")
        if matched_mode:
            explanation_parts.append(f"Mode: {matched_mode}")
        if doctor_name:
            explanation_parts.append(f"Doctor Name: {doctor_name}")
        if sort_override:
            explanation_parts.append(f"Sorted by: {sort_override}")

        explanation = "; ".join(explanation_parts) if explanation_parts else "Showing PMDC-verified specialists across Pakistan."

        return {
            "original_query": query,
            "matched_specialty": best_spec,
            "matched_specialty_display": best_spec_display,
            "matched_city": matched_city,
            "matched_mode": matched_mode,
            "matched_fee_preference": fee_pref,
            "sort_preference": sort_override,
            "extracted_doctor_name": doctor_name,
            "confidence_score": min(best_score * 0.25, 0.99) if best_score > 0 else 0.0,
            "explanation": explanation,
            "all_matches": sorted(all_matches, key=lambda m: m["score"], reverse=True)[:3]
        }

    def search_doctors_ai(
        self,
        query: Optional[str] = None,
        city: Optional[str] = None,
        specialty: Optional[str] = None,
        mode: Optional[str] = None,
        min_rating: Optional[float] = None,
        max_fee: Optional[float] = None,
        sort_by: Optional[str] = None,
        page: int = 1,
        page_size: int = 12,
    ) -> Dict[str, Any]:
        """
        Executes natural-language search with intent extraction and intelligent candidate filtering.
        """
        parsed = self.parse_natural_language_query(query or "")

        # Natural language extractions act as intelligent defaults; explicit parameters override
        effective_specialty = specialty or parsed.get("matched_specialty")
        effective_city = city or parsed.get("matched_city")
        effective_mode = mode or parsed.get("matched_mode")
        effective_sort = sort_by or parsed.get("sort_preference") or "score"
        effective_search = parsed.get("extracted_doctor_name")

        # If query was a search query without specific specialty, pass to free-text filter
        if not effective_specialty and query and not parsed.get("matched_city"):
            effective_search = query

        results = self.recommend_doctors(
            specialty=effective_specialty,
            city=effective_city,
            mode=effective_mode,
            min_rating=min_rating,
            max_fee=max_fee,
            search=effective_search,
            sort_by=effective_sort,
            page=page,
            page_size=page_size,
        )

        results["query"] = query
        results["parsed_intent"] = parsed
        return results

    def get_specialty_directory(self) -> List[Dict[str, Any]]:
        """
        Returns comprehensive specialty directory with live doctor counts, fee ranges,
        common symptoms, and conditions treated.
        """
        spec_counts = Counter(d.get("primary_specialty") for d in self.doctors)
        directory = []
        for item in SPECIALTY_CATALOG:
            target_spec = item["dataset_specialty"]
            count = spec_counts.get(target_spec, 0)

            # Top cities for this specialty
            city_counts = Counter(d.get("city") for d in self.doctors if d.get("primary_specialty") == target_spec)
            top_cities = [c for c, _ in city_counts.most_common(4)]

            # Fee range
            fees = [d.get("fee_pkr", 0) for d in self.doctors if d.get("primary_specialty") == target_spec and d.get("fee_pkr")]
            min_fee = min(fees) if fees else 1500
            max_fee = max(fees) if fees else 5000

            directory.append({
                "id": item["id"],
                "name": item["name"],
                "dataset_specialty": target_spec,
                "urdu_title": item["urdu_title"],
                "icon": item["icon"],
                "summary": item["summary"],
                "common_symptoms": item["common_symptoms"],
                "conditions_treated": item["conditions_treated"],
                "doctor_count": count,
                "min_fee": min_fee,
                "max_fee": max_fee,
                "top_cities": top_cities,
            })

        return directory

# Global singleton
recommendation_service = DoctorRecommendationService()
