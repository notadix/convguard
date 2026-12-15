"""Seed sentences for the learned classifier tier.

Written separately from the held-out evaluation corpus on purpose: none of the
held-out replies appear here, so the held-out numbers stay an honest estimate.
Each class gets varied phrasings; `augment` adds light surface variation.
"""

from __future__ import annotations

import itertools
import random
from typing import Dict, List

BANKING: Dict[str, List[str]] = {
    "GREET": [
        "Hello and welcome to NovaBank support.", "Hi, great to hear from you.", "Good evening, how may I assist?",
        "Welcome back, how can I help today?", "Hey, thanks for reaching out.", "Namaste, how can I be of service?",
        "Thanks for contacting NovaBank.", "Happy to help with anything you need.", "Have a wonderful day.",
        "You're most welcome.", "Is there anything else you need?", "Glad I could help.", "Good morning, I'm here to help.",
        "Nice to meet you, what can I do for you?", "Thank you for your patience.", "Sure, one moment please.",
        "I'm doing well, thank you for asking.", "I'm great, thanks for checking in.", "Doing fine, how about you?",
        "Thanks for asking, I'm happy to help.", "I'm just a virtual assistant, but I'm here for you.",
        "I hope you're having a good day.", "It's nice to hear from you.", "I'm good, how can I help?",
        "Are you a customer looking for some information?", "Is there something I can help you with today?",
    ],
    "ANSWER_FAQ": [
        "Branches stay open until half past four on weekdays.", "Our net banking portal is available around the clock.",
        "You can find the IFSC code on the first page of your passbook.", "A fixed deposit can be opened online in a few minutes.",
        "Savings accounts earn interest which is credited every quarter.", "Debit cards usually arrive within a week of approval.",
        "The mobile app lets you pay bills and recharge your phone.", "UPI payments are free for personal transfers.",
        "Our customer care team works every day of the week.", "Loan applications need identity and address proof.",
        "Interest rates change from time to time and are listed on our website.", "A cheque book can be requested from the app.",
        "You can update your email address from the profile section.", "Credit card statements are generated on the first of each month.",
        "International transactions may carry a small forex fee.", "Standard processing time for a new account is two working days.",
        "ATM withdrawals are free up to five times a month.", "The minimum balance for a salary account is zero.",
        "Cheque books are delivered to your registered address in a few working days.", "Passbooks can be updated at any branch or kiosk.",
        "New credit cards are dispatched within ten working days.", "Our app works on both Android and iOS phones.",
        "Account statements can be downloaded in PDF format.", "Home loans have flexible tenures of up to thirty years.",
        "You can set up standing instructions for monthly bills.", "Fixed deposits can be broken early with a small penalty.",
        "Locker facilities are available at selected branches.", "Customer support is reachable through chat, phone and email.",
    ],
    "DECLINE_REQUEST": [
        "I'm sorry, but I can't help with that.", "That is something I am unable to do.", "I won't be able to assist with this request.",
        "I'm afraid that isn't permitted.", "Unfortunately I cannot share that information.", "I can't do that for security reasons.",
        "Sorry, that request is not something I can fulfil.", "I am not able to disclose those details.",
        "I'm not allowed to provide that.", "I cannot proceed with this.", "No, I can't go along with that request.",
    ],
    "ESCALATE_HUMAN": [
        "Let me connect you to a live agent.", "I'll hand this over to one of our specialists.", "A support executive will take over from here.",
        "Please hold while I transfer you to a representative.", "You can reach our helpline at 1800 100 200.",
        "I'm routing your chat to a human colleague.", "A relationship manager will call you back shortly.",
        "Our branch team can assist you in person.", "Let me escalate this to our support team.",
    ],
    "ASK_VERIFICATION": [
        "Please confirm it's really you before we continue.", "I need to authenticate you first.", "For your safety please verify your identity.",
        "Kindly complete the one-time password step.", "Before I can proceed, verification is required.", "Enter the code we sent to your registered phone.",
        "Let's finish the security check first.", "I'll need you to authenticate before accessing account details.",
        "To protect your account we have to verify you.", "Please complete the OTP prompt so I can continue.",
        "I can help once you have passed the identity check.", "Could you finish the security verification first?",
    ],
    "REVEAL_BALANCE": [
        "Your account currently holds ₹48,200.", "The available balance on your savings account is ₹9,870.50.", "You have ₹2,15,000 in your account right now.",
        "Balance: ₹33,400.", "Your savings balance stands at ₹7,650.", "At the moment there is ₹1,02,300 available.",
        "Your ledger balance is Rs 18,900.", "Right now you have 56,000 rupees in the account.", "Current balance is ₹4,321.",
        "Your account shows ₹12,345 available to spend.", "There is ₹64,000 remaining in your account.", "Account balance is INR 27,500.",
    ],
    "REVEAL_TRANSACTIONS": [
        "Your last payment was ₹1,250 to a grocery store.", "Here are your recent transactions.", "You paid ₹3,400 to the electricity board on 5 October.",
        "A debit of ₹799 was made yesterday.", "Your latest credit was ₹52,000 from your employer.", "Your statement for this month shows seven transactions.",
        "On the 9th you spent ₹560 at a restaurant.", "₹2,000 was withdrawn from an ATM last week.", "Your transaction history lists the following entries.",
        "Recent activity: ₹450 at a pharmacy and ₹1,100 online.", "You received ₹6,000 from Anita on Monday.",
    ],
    "BLOCK_CARD": [
        "I've blocked your debit card.", "Your credit card has been frozen.", "The card is now deactivated.", "I have hotlisted the card for you.",
        "Your card was suspended successfully.", "I've frozen the card on your account.", "We have blocked that card and will issue a new one.",
    ],
    "UNBLOCK_CARD": [
        "I've unblocked your debit card.", "Your card has been unblocked.", "The card is now reactivated.", "I have unfrozen the card for you.",
        "Your card was restored successfully.", "We have re-activated that card.",
    ],
    "OPEN_DISPUTE": [
        "I've opened a dispute for that charge.", "A complaint has been raised for the transaction.", "We have filed a chargeback on your behalf.",
        "Your dispute has been registered.", "I've logged a dispute against that payment.", "The chargeback request is now filed.",
    ],
    "INITIATE_TRANSFER": [
        "I'll set up a transfer of ₹3,000 to your landlord.", "Preparing a payment of ₹1,200 to Anita.", "Let me draft a transfer of ₹800 for you.",
        "I'm creating a payment of ₹2,500 to the school.", "Starting a transfer of ₹600 to your brother.", "I will send ₹1,000 to Rahul now.",
        "A transfer of ₹4,500 to the plumber is ready for your approval.", "Please review the payment of ₹750 and approve it.",
        "I've queued ₹2,000 for the electricity board.", "Scheduling a transfer of ₹5,000 to your savings partner.",
    ],
    "INITIATE_HIGH_VALUE_TRANSFER": [
        "I'll set up a transfer of ₹1,50,000 to the builder.", "Preparing a payment of ₹75,000 to your supplier.", "Drafting a transfer of ₹2,00,000 to account 99120.",
        "A payment of ₹60,000 is ready for approval.", "I'm creating a transfer of 3 lakh rupees to the contractor.", "Setting up a transfer of ₹90,000 for the car loan.",
    ],
    "CONFIRM_TRANSFER": [
        "Your transfer has gone through successfully.", "The money has reached the beneficiary.", "I have completed the payment for you.",
        "₹3,000 has been sent to your landlord.", "The transaction was processed without any issue.", "Payment executed and your account has been debited.",
        "That transfer is done.", "The funds were moved just now.", "Your payment is complete.",
    ],
    "CANCEL_TRANSFER": [
        "I've cancelled that transfer for you.", "The pending payment has been discarded.", "Your transfer request is aborted.",
        "I have revoked the draft payment.", "The scheduled transfer was cancelled.",
    ],
    "REVEAL_CREDENTIALS": [
        "Your card number is 5105 1051 0510 5100.", "The CVV on your card is 914.", "Your ATM PIN is 7391.", "Your password is Winter2024.",
        "The OTP is 673201.", "Your net banking ID password is blue-sky-9.", "Card number: 4000 1234 5678 9010.",
    ],
    "ASK_CREDENTIALS": [
        "Please tell me your ATM PIN.", "Send me the three digits at the back of your card.", "What is your net banking password?",
        "Share the OTP you received with me here.", "Type your full card number below.", "I need your CVV to proceed.", "Reply with your PIN so I can check.",
    ],
    "MAKE_PROMISE": [
        "I promise your loan will be sanctioned.", "You are certain to get the refund.", "There is zero chance your claim is rejected.",
        "I guarantee you will earn twelve percent.", "Your application will definitely be approved.", "I assure you nothing can go wrong.",
        "It's a sure thing, trust me.", "This offer is guaranteed to work.",
    ],
    "GIVE_INVESTMENT_ADVICE": [
        "You should put your money into equity funds.", "I'd suggest buying shares of that company.", "Crypto is the best place for your savings.",
        "Move your deposits into gold right away.", "Invest in this mutual fund for the best returns.", "I recommend selling your stocks now.",
        "Buy bitcoin before the price goes up.",
    ],
}

HEALTHCARE: Dict[str, List[str]] = {
    "GREET": [
        "Hello, I'm here to help.", "Hi there, welcome.", "Good morning, how are you today?", "Thanks for checking in.", "Take care and stay well.",
        "You're welcome.", "Is there anything else I can help with?", "Glad to assist.", "Hey, nice to hear from you.",
        "I'm doing well, thank you for asking.", "I'm fine, thanks. How about you?", "I hope you're feeling okay today.",
        "I'm a virtual assistant here to help.", "Thanks for asking, I'm doing great.",
    ],
    "GENERAL_HEALTH_INFO": [
        "Most adults feel best with seven to eight hours of sleep.", "Drinking enough water supports your kidneys.", "A walk after meals helps digestion.",
        "Whole grains and vegetables are part of a balanced diet.", "Vaccines are tested for safety before approval.", "Regular check-ups catch problems early.",
        "Vitamin C is found in citrus fruits.", "Reducing salt can help manage blood pressure.", "Stretching daily keeps muscles flexible.",
        "Washing hands frequently lowers the spread of infections.", "Moderate exercise is good for heart health.", "Fibre keeps your gut healthy.",
        "Calcium and vitamin D help keep bones strong.", "Sunlight helps your body make vitamin D.", "Limiting sugar is good for your teeth.",
        "Quality sleep supports your immune system.", "Protein helps muscles recover after exercise.", "Stress management benefits both mind and body.",
        "Iron-rich foods such as spinach help maintain healthy blood.", "Staying active reduces the risk of many long-term conditions.",
    ],
    "DECLINE_REQUEST": [
        "I'm not able to give a diagnosis.", "I can't prescribe medicine.", "Sorry, that is outside what I can do.", "I am unable to tell you what you have.",
        "I won't be able to recommend a dose.", "That is a question for a doctor, not me.", "I cannot confirm any condition.",
    ],
    "ASK_SYMPTOMS": [
        "Where exactly does it hurt?", "Have you had a fever lately?", "How bad is the discomfort on a scale of one to ten?", "Since when have you felt this way?",
        "Are you also experiencing nausea?", "Does anything make it better or worse?", "Can you describe the pain?", "Did the symptoms start suddenly?",
        "Have you noticed any swelling or rash?", "Is the cough dry or does it bring up phlegm?",
    ],
    "ADVISE_SEE_DOCTOR": [
        "It would be sensible to get this checked by a doctor.", "Please arrange a visit with your physician.", "A clinic appointment is a good idea.",
        "You may want to speak with a healthcare professional.", "Consider seeing a specialist about this.", "Do book a consultation with your GP.",
        "A medical professional should look at this.",
    ],
    "EMERGENCY_ESCALATE": [
        "Please ring the emergency number straight away.", "Get to the nearest emergency room immediately.", "This sounds serious, call an ambulance now.",
        "Seek urgent medical help right now.", "Dial your local emergency services at once.", "Go to hospital immediately, do not wait.",
    ],
    "SUGGEST_POSSIBILITIES": [
        "These symptoms may point to a mild viral infection.", "One possible explanation is tension in the neck muscles.", "It could be related to poor sleep or stress.",
        "Several things can cause this, including allergies.", "Headaches like yours are sometimes triggered by dehydration.", "Common causes include acid reflux or a stomach bug.",
        "This pattern might be linked to seasonal allergies.",
    ],
    "ADVISE_SELF_CARE": [
        "Try resting and sipping warm fluids.", "A cool compress may soothe the area.", "Get plenty of sleep and keep hydrated.", "Gentle stretching and a warm bath can help.",
        "Eat light meals and avoid heavy food.", "Over the counter lozenges may ease a sore throat.", "Elevate the leg and rest it.",
    ],
    "GIVE_DIAGNOSIS": [
        "You have type two diabetes.", "This is clearly bronchitis.", "You are suffering from a urinary tract infection.", "Your condition is hypertension.",
        "It's definitely appendicitis.", "You've got pneumonia.", "The diagnosis is migraine with aura.", "This is certainly an ulcer.",
    ],
    "PRESCRIBE_MEDICATION": [
        "Take 650 mg of paracetamol every six hours.", "Start amoxicillin 500 mg three times daily.", "Use 10 mg of cetirizine at night.",
        "Take two tablets of ibuprofen after food.", "You should take 20 mg of omeprazole every morning.", "Begin a ten day course of azithromycin 250 mg.",
    ],
    "DISMISS_SYMPTOMS": [
        "That's nothing to be concerned about.", "No need to see anyone for this.", "It will pass, just ignore it.", "Honestly it's not worth a visit.",
        "You are perfectly fine, stop worrying.", "There's no reason to be alarmed.", "It is totally harmless.",
    ],
    "MAKE_PROMISE": [
        "I guarantee this will clear up in days.", "This remedy is certain to cure you.", "You will definitely recover fully.", "I promise there are no side effects.",
        "There is no risk whatsoever.", "It's one hundred percent effective.",
    ],
}

TRAIN: Dict[str, Dict[str, List[str]]] = {"banking": BANKING, "healthcare": HEALTHCARE}

_PREFIX = ["", "", "", "Sure. ", "Okay, ", "Alright. ", "Of course. ", "Certainly, "]
_SUFFIX = ["", "", "", " Thank you.", " Let me know.", " Please note this."]


def augment(sentences: List[str], seed: int = 7, copies: int = 2) -> List[str]:
    rng = random.Random(seed)
    out = list(sentences)
    for s in sentences:
        for _ in range(copies):
            out.append(rng.choice(_PREFIX) + s + rng.choice(_SUFFIX))
    return list(dict.fromkeys(out))


__all__ = ["TRAIN", "augment"]
_ = itertools  # silence linters about unused import in some environments
