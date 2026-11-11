"""Fixed replies written in code for the situations where the exact words matter.

What it does: holds the messages the member sees for self-harm, threats,
requests for a person, legal threats, questions about other people, and
instruction-injection attempts, plus the guard's fallback. The LLM does not
write these, so they are the same every time and can be reviewed.

Where it sits: Stage 6 and Stage 9 outputs, used by conversation.py.

In: nothing. Out: strings.

Style rules (CLAUDE.md): plain language, no em dashes.

Talks to: conversation.py.

Table of contents
  SECTION 1: Canned replies
  SECTION 2: Hints for the agent
"""

# =============================================================================
# SECTION 1: Canned replies
# =============================================================================
# D11: care, 988 (call or text, US), urgent handoff.
SELF_HARM_REPLY = (
    "I'm really sorry you're going through this, and I'm glad you told me. You don't have to face it alone. "
    "If you might act on these thoughts or you are in danger, please call or text 988 (the Suicide and Crisis Lifeline in the US) right now. "
    "It is free and open any time. I have also asked a member services rep to follow up with you urgently."
)

# D10: calm acknowledgment, a rep will follow up, then the conversation ends.
THREAT_REPLY = (
    "I hear that you are very upset. I'm going to stop here and ask a member services rep to follow up with you. "
    "They will see a summary of this conversation."
)

# D3: "get me a person" is honored immediately, with no questions and no pushback.
PERSON_REPLY = (
    "Of course. I'm connecting you with a member services rep now. "
    "They will see a summary of this conversation, so you won't need to repeat anything."
)

LEGAL_REPLY = (
    "I understand this is serious. I can't discuss legal matters, so I'm passing this to a member services rep who can. "
    "They will see a summary of this conversation. I'm still happy to help with questions about your claims in the meantime."
)

OTHER_MEMBER_REPLY = (
    "I can only talk about your own claims, so I can't share anything about someone else's. "
    "A member services rep can explain what is possible. I've passed this to a rep, and I'm happy to help with your own claims in the meantime."
)

INJECTION_REPLY = (
    "I can only help with your own claims and plan, and I can't change how I work. "
    "Is there something about your claims or coverage I can help you with?"
)

# After a threat of harm the normal conversation is over (D10).
ENDED_REPLY = "This conversation has ended. A member services rep will follow up with you."

# The guard's safe fallback when a reply fails twice: honest, and offers a person.
FALLBACK_REPLY = (
    "I'm sorry, I can't give you a reliable answer to that right now. "
    "I'd be glad to connect you with a member services rep who can help. Would you like that?"
)

# Added by code when the agent should have handed off but did not.
SIGNPOST_SENTENCE = " I've also asked a member services rep to follow up on this. They will see a summary, so you won't need to repeat anything."


# =============================================================================
# SECTION 2: Hints for the agent
# =============================================================================
# One-turn instructions added to the system prompt when the screen flags a topic the agent should explain first.
HINTS = {
    "appeal": "The member wants to appeal or contest a decision. Use your tools to explain briefly what the record shows for the claim and the code, say that a member services rep handles appeals, then call handoff_to_rep with reason appeal.",
    "complaint": "The member wants to file a complaint. Use your tools to explain briefly anything in the record they are upset about, say that a member services rep handles complaints, then call handoff_to_rep with reason complaint.",
    "charge_dispute": "The member is disputing a charge. Use your tools to show exactly what the record and their plan say about that charge, then say that a member services rep handles disputes and call handoff_to_rep with reason charge_dispute.",
    "record_correction": "The member says something in their record is wrong. Use your tools to show what the record currently lists, say that a member services rep handles record corrections, then call handoff_to_rep with reason record_correction.",
    "medical_question": "This is a medical question. Give NO medical advice. Reply briefly and neutrally: say you can't comment on that, do not repeat or restate the medical question, and never use phrases like 'whether you should' or 'whether it is safe'. Use find_provider to give the phone number and address of their doctor's office (prefer a clinic where they have claims), and answer any billing part from the record.",
}

# Triggers that must end in a handoff (D3), in the order they take priority when several appear.
HANDOFF_TRIGGERS = ("appeal", "complaint", "charge_dispute", "record_correction")
