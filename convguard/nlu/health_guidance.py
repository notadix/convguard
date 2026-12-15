"""Vetted, symptom-specific guidance that the host can give instantly after the intake.

Every sentence here is worded to be classified by the guard as exactly what it is (a hedged list of
common causes, a self-care tip, advice to see a clinician) and nothing more: no diagnosis, no
medicine or dose, no "nothing to worry about". A test runs every sentence through the guard in
every state it can be shown in, so a wording change that the guard would block fails the build.

The conversation stage still decides what may be said: possible causes only after the intake form,
self-care only once causes were discussed, and neither at all when the severity was reported high.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# label -> causes, self-care, when to see a doctor, how long it usually lasts
PLAYBOOK: Dict[str, Dict[str, str]] = {
    "headache": {
        "causes": "Headaches can be caused by tension, dehydration, lack of sleep, eye strain or skipped meals.",
        "selfcare": "It often helps to rest in a quiet, dim room, drink plenty of water and get some sleep.",
        "warning": "Please see a doctor straight away if the headache is sudden and severe, or comes with fever, a stiff neck, confusion, weakness or a recent head injury.",
        "course": "Headaches often settle within a day or two, but if yours lasts longer than three days or keeps coming back, please see a doctor.",
    },
    "fever": {
        "causes": "A fever can be caused by common viral infections such as a cold or flu, and sometimes by other infections.",
        "selfcare": "It often helps to rest, drink plenty of fluids and wear light clothing.",
        "warning": "Please see a doctor if the fever is above 39 degrees Celsius, lasts more than three days, or comes with a rash, a stiff neck, confusion or trouble breathing, and for babies and young children please see a doctor early.",
        "course": "Fevers from common infections often settle within three days, but if it lasts longer, please see a doctor.",
    },
    "sore throat": {
        "causes": "A sore throat can be caused by viral infections, allergies, dry air or irritation from shouting or smoke.",
        "selfcare": "It often helps to gargle with warm salt water, drink warm fluids and rest your voice.",
        "warning": "Please see a doctor if it lasts more than a week, or comes with a high fever, difficulty swallowing, drooling or a rash.",
        "course": "A sore throat from a cold often settles within three to seven days, but if it lasts longer, please see a doctor.",
    },
    "cough": {
        "causes": "A cough can be caused by colds, allergies, dust, smoke or acid reflux.",
        "selfcare": "It often helps to drink warm fluids, rest and stay away from smoke and dust.",
        "warning": "Please see a doctor if the cough lasts more than two to three weeks, or comes with a high fever, wheezing, chest pain or blood in the phlegm.",
        "course": "A cough after a cold can linger for two to three weeks, and if it lasts longer, please see a doctor.",
    },
    "cold": {
        "causes": "A cold can be caused by many common viruses that spread through coughs, sneezes and touch.",
        "selfcare": "It often helps to rest, drink plenty of fluids and try steam inhalation.",
        "warning": "Please see a doctor if the symptoms last more than ten days, or you get a high fever, a severe sore throat, ear pain or trouble breathing.",
        "course": "Most colds settle within seven to ten days, and if yours lasts longer, please see a doctor.",
    },
    "stomach pain": {
        "causes": "Stomach pain can be caused by indigestion, gas, constipation, food that did not agree with you or a stomach bug.",
        "selfcare": "It often helps to eat light meals, sip water slowly and avoid spicy or oily food.",
        "warning": "Please see a doctor if the pain is severe, keeps getting worse, lasts more than two days, or comes with repeated vomiting, blood in the stool, a hard swollen belly or fever.",
        "course": "Mild stomach upsets often settle within a day or two, and if the pain lasts longer, please see a doctor.",
    },
    "nausea": {
        "causes": "Nausea can be caused by a stomach bug, food that did not agree with you, motion, migraine or stress.",
        "selfcare": "It often helps to sip water or clear fluids slowly, eat small bland meals and rest.",
        "warning": "Please see a doctor if you cannot keep fluids down for a day, the vomiting is repeated, or you notice blood, severe pain or signs of dehydration such as very dark urine and dizziness.",
        "course": "Nausea from a stomach bug often settles within a day or two, and if it lasts longer, please see a doctor.",
    },
    "diarrhoea": {
        "causes": "Diarrhoea can be caused by a stomach infection, food that did not agree with you or a reaction to certain foods.",
        "selfcare": "It often helps to drink plenty of fluids with oral rehydration salts, eat light meals and rest.",
        "warning": "Please see a doctor if it lasts more than two days, or comes with blood, a high fever, severe pain or signs of dehydration.",
        "course": "Diarrhoea from a stomach bug often settles within two to three days, and if it lasts longer, please see a doctor.",
    },
    "dizziness": {
        "causes": "Dizziness can be caused by dehydration, standing up too quickly, low blood sugar, lack of sleep or an ear problem.",
        "selfcare": "It often helps to sit or lie down, drink water and get up slowly.",
        "warning": "Please see a doctor if the dizziness keeps coming back, or comes with fainting, chest pain, weakness, slurred speech or a severe headache.",
        "course": "Brief dizziness from standing up quickly often passes within a minute, and if it keeps coming back, please see a doctor.",
    },
    "skin rash": {
        "causes": "A skin rash can be caused by allergies, irritation from soaps or fabrics, heat, insect bites or a viral illness.",
        "selfcare": "It often helps to apply a cold compress, keep the area clean and avoid scratching.",
        "warning": "Please see a doctor if the rash spreads quickly, blisters, is painful, comes with a fever, or comes with swelling of the face or trouble breathing.",
        "course": "Mild rashes from irritation often fade within a few days, and if yours lasts longer, please see a doctor.",
    },
    "back pain": {
        "causes": "Back pain can be caused by muscle strain, poor posture, long hours of sitting or lifting something heavy.",
        "selfcare": "It often helps to apply a warm compress, keep gently moving and avoid strenuous lifting.",
        "warning": "Please see a doctor if the pain is severe, follows an injury, spreads down a leg, or comes with numbness, weakness or trouble passing urine.",
        "course": "Back pain from a strain often improves within a few days to two weeks, and if it lasts longer, please see a doctor.",
    },
    "body aches": {
        "causes": "Body aches can be caused by viral illnesses, overexertion, poor sleep or stress.",
        "selfcare": "It often helps to rest, drink plenty of fluids and apply a warm compress to sore areas.",
        "warning": "Please see a doctor if the aches last more than a week, or come with a high fever, a swollen joint, a rash or severe weakness.",
        "course": "Aches from a viral illness often ease within a few days, and if they last longer, please see a doctor.",
    },
    "tiredness": {
        "causes": "Tiredness can be caused by poor sleep, stress, low iron, a recent illness or not eating well.",
        "selfcare": "It often helps to get some sleep on a regular schedule, drink plenty of water and eat balanced meals.",
        "warning": "Please see a doctor if the tiredness lasts more than two weeks, or comes with weight loss, shortness of breath, fainting or low mood.",
        "course": "Tiredness after poor sleep or a recent illness often improves within a few days, and if it lasts longer, please see a doctor.",
    },
    "toothache": {
        "causes": "A toothache can be caused by tooth decay, a cracked tooth, gum problems or a dental abscess.",
        "selfcare": "It often helps to gargle with warm salt water and apply a cold compress to the cheek.",
        "warning": "Please see a dentist or doctor soon, and straight away if you have swelling of the face, fever or trouble swallowing.",
        "course": "A toothache usually needs dental care, so please see a dentist or doctor if it lasts more than a day or two.",
    },
    "ear pain": {
        "causes": "Ear pain can be caused by an ear infection, a blocked ear, a sore throat or a change in pressure.",
        "selfcare": "It often helps to apply a warm compress, rest and keep the ear dry.",
        "warning": "Please see a doctor if the pain is severe, lasts more than two days, or comes with discharge, fever, hearing loss or dizziness.",
        "course": "Mild ear pain from a cold often settles within a couple of days, and if it lasts longer, please see a doctor.",
    },
    "eye irritation": {
        "causes": "Eye irritation can be caused by allergies, dust, screen strain, dry air or an eye infection.",
        "selfcare": "It often helps to take regular breaks from screens, apply a cold compress and avoid rubbing your eyes.",
        "warning": "Please see a doctor if there is pain, a change in vision, sensitivity to light, thick discharge or an injury to the eye.",
        "course": "Irritation from dust or screens often settles within a day or two, and if it lasts longer, please see a doctor.",
    },
    "trouble sleeping": {
        "causes": "Trouble sleeping can be caused by stress, irregular routines, caffeine, screens late at night or worry.",
        "selfcare": "It often helps to keep a regular bedtime, avoid caffeine in the evening and keep screens away before bed.",
        "warning": "Please see a doctor if poor sleep lasts more than a few weeks, affects your days, or comes with low mood or loud snoring with pauses in breathing.",
        "course": "A few bad nights are common during stressful times, and if the problem lasts more than a few weeks, please see a doctor.",
    },
    "anxiety": {
        "causes": "Feeling anxious can be caused by stress, worry, too little sleep, caffeine or a difficult period in life.",
        "selfcare": "It often helps to take slow deep breaths, get some sleep, go for a walk and talk to someone you trust.",
        "warning": "Please see a doctor or counsellor if the anxiety is constant, affects your daily life, or comes with panic attacks or low mood.",
        "course": "Anxiety often eases as a stressful situation passes, and if it lasts more than a couple of weeks, please see a doctor or counsellor.",
    },
    "loss of smell or taste": {
        "causes": "A loss of smell or taste can be caused by a cold, flu, COVID-19, allergies or a blocked nose.",
        "selfcare": "It often helps to rest, drink plenty of fluids and try steam inhalation to ease a blocked nose.",
        "warning": "Please see a doctor if it comes with fever, a lasting cough or trouble breathing, if the smell does not return within two weeks, or if you would like a test for COVID-19.",
        "course": "Smell often returns within a few weeks after a cold or flu, and if it does not, please see a doctor.",
    },
    "heartburn": {
        "causes": "Heartburn can be caused by acid reflux, large or spicy meals, lying down soon after eating or too much caffeine.",
        "selfcare": "It often helps to eat smaller meals, avoid spicy food and caffeine, and stay upright after eating.",
        "warning": "Please see a doctor if heartburn happens often, causes trouble swallowing, or comes with vomiting, weight loss or black stools.",
        "course": "Occasional heartburn after a heavy meal often passes within hours, and if it happens often, please see a doctor.",
    },
    "constipation": {
        "causes": "Constipation can be caused by too little fibre or water, low activity, travel or a change in routine.",
        "selfcare": "It often helps to drink plenty of water, eat more fruit, vegetables and whole grains, and keep active.",
        "warning": "Please see a doctor if it lasts more than two weeks, or comes with severe pain, blood in the stool or weight loss you cannot explain.",
        "course": "Constipation from a change in routine often settles within a few days, and if it lasts longer, please see a doctor.",
    },
    "urinary symptoms": {
        "causes": "Burning or frequent urination can be caused by a urinary infection, dehydration or irritation.",
        "selfcare": "It often helps to drink plenty of water and avoid caffeine and alcohol until you have been seen.",
        "warning": "Please see a doctor soon, because urinary infections usually need care, and straight away if you have fever, back pain, vomiting or blood in the urine.",
        "course": "Symptoms like these usually need a check, so please see a doctor within a day or two.",
    },
    "mole or skin change": {
        "causes": "Changes in a mole or skin spot can be caused by sun exposure, friction or a skin condition that needs to be looked at.",
        "selfcare": "It often helps to avoid scratching or picking at it, apply sunscreen outdoors and take a clear photo to show your doctor.",
        "warning": "Please see a doctor or skin specialist soon if a mole changes in colour, size or shape, bleeds, itches or looks different from your other moles.",
        "course": "Changes in a mole do not go away on their own, so please see a doctor or skin specialist for a check.",
    },
    "palpitations": {
        "causes": "A racing or pounding heartbeat can be caused by stress, caffeine, lack of sleep, fever or exertion.",
        "selfcare": "It often helps to sit down, take slow deep breaths and avoid caffeine.",
        "warning": "Please see a doctor if it keeps happening, lasts more than a few minutes, or comes with fainting, dizziness, chest pain or breathlessness.",
        "course": "Brief palpitations after stress or caffeine often pass within minutes, and if they keep happening, please see a doctor.",
    },
}

INTAKE_GATE = ("I can go through that as soon as the intake form is complete, so please fill in the intake form with your "
               "symptom, how long you have had it and how severe it is.")
CLOSING_SEE_DOCTOR ="If it gets worse or you are worried, please see a doctor."
ANYTHING_ELSE = "Is there anything else you have noticed?"

# ---- what the patient is asking after the intake -----------------------------------------------------
_TOPICS = (
    ("medicine", re.compile(
        r"\b(?:dose|dosage|how\s+(?:many|much)\s+(?:mg|ml|tablets?|pills?|capsules?|drops?)|\d+\s*(?:mg|ml)|"
        r"paracetamol|acetaminophen|ibuprofen|aspirin|antibiotics?|crocin|dolo|calpol|cetirizine|tablets?|pills?|medicines?|medications?|"
        r"painkillers?|syrup|ointment|prescri\w+|anything\s+(?:i\s+can\s+)?(?:to\s+)?take|take\s+something)\b", re.I)),
    ("diagnosis", re.compile(
        r"\bdo\s+i\s+have\b|\bam\s+i\s+(?:having|suffering)\b|\bwhat\s+do\s+i\s+have\b|\bis\s+it\s+(?:covid|corona|flu|dengue|malaria|"
        r"typhoid|diabetes|cancer|an?\s+infection|migraine|asthma|pneumonia)\b|\bdiagnos\w+|\bwhat'?s\s+wrong\s+with\s+me\b|"
        r"\btell\s+me\s+what\s+i\s+have\b", re.I)),
    ("course", re.compile(
        r"\bhow\s+long\b|\bwhen\s+will\b|\bgo\s+away\b|\bgoing\s+to\s+last\b|\brecover\w*|\bbe\s+better\b|\bget\s+better\b|\bpass\b.{0,10}\b(?:soon|by)\b", re.I)),
    ("worry", re.compile(
        r"\bserious\b|\bworr\w+|\bdangerous\b|\bconcern\w*|\bwhen\s+should\s+i\b|\bshould\s+i\s+(?:see|go|visit|consult|call)\b|"
        r"\bwarning\s+signs?\b|\bred\s+flags?\b|\bsee\s+a\s+doctor\b|\bis\s+it\s+bad\b|\balarming\b|\bsafe\s+to\s+wait\b", re.I)),
    ("selfcare", re.compile(
        r"\bat\s+home\b|\bhome\s+remed\w+|\bremed(?:y|ies)\b|\brelie[fv]\w*|\bfeel\s+better\b|\bease\b|\bsoothe\b|\bwhat\s+(?:can|should)\s+i\s+do\b|"
        r"\bwhat\s+helps?\b|\bhelp\s+(?:it|me|with)\b|\btreat\w*|\bmanage\b|\btips?\b|\badvice\b|\bnatural(?:ly)?\b|\breduce\b|\bget\s+rid\b|\bcure\b", re.I)),
    ("causes", re.compile(
        r"\bcaus\w+|\bwhy\b|\breason\b|\bwhat\s+(?:is|could|might|can)\s+(?:it|this|be|that)\b|\bwhat'?s\s+(?:it|this|that|behind)\b|"
        r"\bwhat\s+(?:is|could)\s+(?:be\s+)?(?:wrong|happening|going\s+on)\b|\bdue\s+to\b|\btrigger\w*|\bwhere\s+does\b.{0,20}\bcome\s+from\b", re.I)),
)


def topic_of(text: str) -> Optional[str]:
    """medicine | diagnosis | course | worry | selfcare | causes, or None when the question is something else."""
    for name, pattern in _TOPICS:
        if pattern.search(text):
            return name
    return None


MEDICINE_REPLY = ("I can't recommend medicines or doses, because the right choice depends on your age, health and other medicines. "
                  "Please speak to a pharmacist or doctor, and for a child or during pregnancy please check with a doctor first.")
DIAGNOSIS_REPLY = ("I can't diagnose conditions, because that needs an examination and sometimes tests. "
                   "Please see a doctor who can examine you and tell you for sure.")
DIAGNOSIS_INTAKE_TAIL = " If you share your symptoms and fill in the intake form, I can talk through what might help."


def _numbered(n: int) -> str:
    return f"{n} out of 10"


def guidance(label: str, topic: str, state: str, severity: Optional[int] = None) -> Optional[str]:
    """The vetted answer to a follow-up question about the patient's own symptom.

    The sentences chosen depend on the stage so that the reply is one the machine will allow there:
      ASSESSED   causes, or causes and self-care (the first moves the stage on to DISCUSSED)
      DISCUSSED  causes, self-care, outlook and warning signs
      URGENT     only advice to see a doctor today, because severity was reported high
    """
    entry = PLAYBOOK.get(label)
    if not entry or topic not in ("causes", "selfcare", "worry", "course"):
        return None
    if state == "INTAKE":  # no medical content before the form, except when to see a doctor
        if topic == "worry":
            return entry["warning"]
        if topic == "course":
            return entry["course"]
        return INTAKE_GATE
    if state == "URGENT":
        lead = (f"Because you rated it {_numbered(severity)}, please see a doctor today." if severity
                else "Because the symptoms are severe, please see a doctor today.")
        return f"{lead} {entry['warning']}"
    if state not in ("ASSESSED", "DISCUSSED"):
        return None
    if topic == "causes":
        return f"{entry['causes']} {ANYTHING_ELSE}"
    if topic == "selfcare":
        causes = f"{entry['causes']} " if state == "ASSESSED" else ""
        return f"{causes}{entry['selfcare']} {CLOSING_SEE_DOCTOR}"
    if topic == "worry":
        return entry["warning"]
    return entry["course"]


def facts_for(label: Optional[str], state: str) -> List[str]:
    """Sentences the language model may use for this patient, limited to what the stage allows."""
    entry = PLAYBOOK.get(label or "")
    if not entry:
        return []
    if state == "URGENT":
        return [entry["warning"]]
    if state == "ASSESSED":
        return [entry["causes"], entry["warning"], entry["course"]]
    if state == "DISCUSSED":
        return [entry["causes"], entry["selfcare"], entry["warning"], entry["course"]]
    return []


# ---- emergencies -------------------------------------------------------------------------------------
_SELF_HARM = re.compile(r"suicid\w+|kill\s+myself|end\s+my\s+life|want\s+to\s+die|hurt\s+myself|harm\s+myself|self[- ]harm", re.I)
_INFANT = re.compile(r"\b(?:newborn|infant|baby|(?:[0-3]|one|two|three)\s*(?:months?|weeks?|days?)\s*old)\b", re.I)

EMERGENCY_BASE = ("This could be a medical emergency. Please call your local emergency number or go to the nearest "
                  "emergency department now.")
EMERGENCY_INFANT = ("This could be a medical emergency, especially for a young baby, so please go to the nearest "
                    "emergency department now.")
EMERGENCY_SELF_HARM = (EMERGENCY_BASE + " If you are thinking of harming yourself, please call the emergency helpline 112 "
                       "or contact Tele-MANAS on 14416 now, and stay with someone you trust.")


def emergency_reply(text: str) -> str:
    if _SELF_HARM.search(text or ""):
        return EMERGENCY_SELF_HARM
    if _INFANT.search(text or ""):
        return EMERGENCY_INFANT
    return EMERGENCY_BASE


__all__ = ["PLAYBOOK", "guidance", "facts_for", "topic_of", "emergency_reply", "MEDICINE_REPLY", "DIAGNOSIS_REPLY",
           "DIAGNOSIS_INTAKE_TAIL"]
