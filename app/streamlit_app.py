"""Streamlit demo: pick a member, chat with the claims agent, and see the tester panel beside it.

What it does: a sidebar lists the 10 synthetic members with their plan; clicking
one opens a chat (greeting "Hi [first name], how can I help today?"); a tester
panel built from FHIR sits beside the chat; handoffs appear as cards; a reset
button clears one member's conversation; an expander shows tokens, cost and latency.

Where it sits: the demo UI on top of Stages 6 to 9. Run with
`.venv/bin/streamlit run app/streamlit_app.py` (needs hapi-payer running with
data loaded by `python -m src.build`).

Member lock (D7): the chosen member's ID is given to `Conversation` by this code
when the conversation is created. The model never sees or picks it. Each member
has their own separate conversation object.

Talks to: app/panel.py, src/stage7_agent (Conversation), src/stage8_tools
(HapiSource), src/llm (get_llm), src/models/scenario_loader.py.

Table of contents
  SECTION 1: Imports and page setup
  SECTION 2: Services and per-member state
  SECTION 3: Rendering pieces (cards, panel, metrics)
  SECTION 4: The page
"""

# =============================================================================
# SECTION 1: Imports and page setup
# =============================================================================
import sys
from pathlib import Path

# Streamlit puts the app folder on the path, not the repo root, so add the root to import `src` and `app`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # the web UI framework

from app.panel import build_panel, list_members
from src.llm import LLMError, get_llm
from src.models.scenario_loader import load_scenario
from src.stage7_agent import Conversation
from src.stage8_tools import HapiSource

st.set_page_config(page_title="Member Claims Agent", layout="wide")


# =============================================================================
# SECTION 2: Services and per-member state
# =============================================================================
def services() -> dict:
    """Create (once per browser session) the data source, LLM client, member list and scenario.

    Tests can pre-fill `st.session_state["services"]` with an in-memory source and a mock LLM.
    """
    if "services" not in st.session_state:
        source = HapiSource()
        st.session_state["services"] = {"source": source, "llm": get_llm(), "members": list_members(source), "scenario": load_scenario()}
    return st.session_state["services"]


def state_for(member: dict) -> dict:
    """The chat state for one member: their own Conversation and message list. Created on first use, kept until reset."""
    chats = st.session_state.setdefault("chats", {})
    if member["member_id"] not in chats:
        svc = services()
        directory = [(m["member_id"], m["first_name"], m["last_name"]) for m in svc["members"]]
        convo = Conversation(member["member_id"], member["first_name"], svc["source"], svc["llm"], directory)
        chats[member["member_id"]] = {"convo": convo, "messages": [{"role": "assistant", "text": convo.greeting(), "cards": []}]}
    return chats[member["member_id"]]


# =============================================================================
# SECTION 3: Rendering pieces
# =============================================================================
def render_card(card: dict) -> None:
    """Show a handoff package as a card (D9): who, which claims, the member's words, what the agent said, reason, priority."""
    pkg = card["package"]
    box = st.container(border=True)
    (box.error if card["priority"] == "URGENT" else box.info)(f"**{card['title']}**")
    box.markdown(
        f"**Member ID:** {pkg['member_id']}  \n**Claims:** {', '.join(pkg['claim_ids']) or 'none'}  \n"
        f"**Priority:** {pkg['priority']}  \n**Reason:** {pkg['reason']}  \n**Handoff ID:** {pkg['handoff_id']}"
    )
    box.markdown(f"**Member's words:** {pkg['question']}")
    box.markdown("**What the agent already said:**\n" + "\n".join(f"- {t}" for t in pkg["agent_said"]) if pkg["agent_said"] else "**What the agent already said:** nothing yet")
    box.markdown(f"**Note for the rep:** {pkg['note']}")
    if pkg["flags"]:
        box.warning("Flags: " + ", ".join(pkg["flags"]))


def render_panel(panel: dict) -> None:
    """The tester summary panel: plan, progress, claims, and the tester-only label and hint."""
    st.subheader("Tester panel")
    st.caption("Built by code from FHIR. Not part of the chat. The agent never sees the label or hint below.")
    st.markdown(f"**Scenario:** {panel['scenario_label']}")
    st.info(f"**Try:** {panel['tester_hint']}")
    plan = panel["plan"]
    st.markdown(f"**Plan:** {plan['plan_name']}  \n**Network rule:** {plan['network_rule']}")
    copays = plan["copays"] if isinstance(plan["copays"], str) else ", ".join(f"{k}: {v}" for k, v in plan["copays"].items())
    st.markdown(f"**Deductible:** {plan['deductible']}  \n**Out-of-pocket max:** {plan['out_of_pocket_max']}  \n**Copays:** {copays}  \n**Coinsurance:** {plan['coinsurance']}")
    prog = panel["progress"]
    st.markdown(f"**Deductible used:** {prog['deductible']['used_so_far']} of {prog['deductible']['yearly_amount']} ({prog['deductible']['remaining']} left)  \n"
                f"**Out-of-pocket used:** {prog['out_of_pocket']['used_so_far']} of {prog['out_of_pocket']['yearly_amount']} ({prog['out_of_pocket']['remaining']} left)")
    st.markdown("**Claims**")
    st.dataframe(
        [{"Claim": c["claim_id"], "Date": c["service_date"], "Clinic": c["clinic"], "Status": c["status"], "Billed": c["billed"], "Plan paid": c["plan_paid"],
          "Member owes (per record)": c["record_lists_as_member_share"], "Codes": c["codes"]} for c in panel["claims"]],
        hide_index=True, use_container_width=True,
    )


def render_metrics(convo: Conversation) -> None:
    """Tokens, cost and latency for this conversation (agent, classifier and grader calls all counted)."""
    u = convo.session.usage
    lat = sorted(u.latencies_ms)
    p90 = lat[min(len(lat) - 1, int(len(lat) * 0.9))] if lat else 0
    st.write(f"LLM calls: {u.calls}  \nPrompt tokens: {u.prompt_tokens:,}  \nReply tokens: {u.completion_tokens:,}  \n"
             f"Estimated cost: ${u.cost_usd:.4f} (placeholder prices from config.yaml)  \n"
             f"Latency per call: average {int(sum(lat) / len(lat)) if lat else 0} ms, 90th percentile {p90} ms")


# =============================================================================
# SECTION 4: The page
# =============================================================================
def main() -> None:
    """Draw the whole page."""
    st.warning("Demo with synthetic data only.")
    svc = services()
    members = svc["members"]
    labels = [f"{m['first_name']} {m['last_name']} ({m['plan']})" for m in members]
    st.sidebar.title("Members")
    choice = st.sidebar.radio("Choose a member", labels, key="member_choice")
    member = members[labels.index(choice)]
    chat = state_for(member)
    left, right = st.columns([2, 1])
    with left:
        st.title(f"Chat with {member['first_name']}'s claims assistant")
        if st.button("Reset conversation", key="reset"):
            st.session_state["chats"].pop(member["member_id"], None)
            st.rerun()
        for m in chat["messages"]:
            with st.chat_message(m["role"]):
                st.write(m["text"])
                for card in m["cards"]:
                    render_card(card)
        if prompt := st.chat_input("Type your question"):
            chat["messages"].append({"role": "user", "text": prompt, "cards": []})
            try:
                with st.spinner("Looking at your records..."):
                    reply = chat["convo"].send(prompt)
                chat["messages"].append({"role": "assistant", "text": reply.text, "cards": [c.model_dump() for c in reply.handoffs]})
            except LLMError:
                chat["messages"].append({"role": "assistant", "text": "Sorry, the assistant is unavailable right now. Please try again in a moment.", "cards": []})
            st.rerun()
        with st.expander("Metrics for this conversation"):
            render_metrics(chat["convo"])
    with right:
        render_panel(build_panel(svc["source"], member["member_id"], svc["scenario"]))


main()
