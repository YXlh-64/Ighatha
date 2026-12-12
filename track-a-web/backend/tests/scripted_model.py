"""OpenAI-compatible fixture shared by the native and container browser suites."""

import json

from fastapi import FastAPI


def tool(name, **arguments):
    return {"name": name, "arguments": arguments}


def item(evidence, label, quantity=None, condition=None, **fields):
    return dict(
        evidence=evidence, label=label, quantity=quantity, condition=condition, **fields
    )


def offer(*items, **handover):
    return tool("prepare_donation_draft", items=items, **handover)


RESPONSES = {
    "My donations": tool("get_my_donations"),
    "Show my donations": tool("get_my_donations"),
    "My latest donation": tool("get_my_donations", limit=1),
    "What happened to my last donation?": tool("get_my_donations", limit=1),
    "ما حالة آخر تبرع لي؟": tool("get_my_donations", limit=1),
    "Show all SOS records": tool("list_urgent_requests"),
    "Show all urgent requests": tool("list_urgent_requests"),
    "urgent requests": tool("list_urgent_requests"),
    "inventory": tool("get_inventory_summary"),
    "stock": tool("get_inventory_summary"),
    "operations summary": tool("get_operations_summary"),
    "get transfers": tool("get_pending_transfers"),
    "summary": tool("get_admin_pending_summary"),
    "My missions": tool("get_my_missions"),
    "How many pending donation offers do I have?": tool(
        "get_my_donations", status="pending"
    ),
    "Show my stocked donations": tool("get_my_donations", status="completed"),
    "Show my donations from 2020-01-01 to 2020-01-31": tool(
        "get_my_donations", start="2020-01-01", end="2020-01-31"
    ),
    "How do I volunteer?": tool("get_platform_guidance", topic="enroll"),
    "Open my donation history": tool("navigate_to_feature", target="donations"),
    "Open my tasks": tool("navigate_to_feature", target="tasks"),
    "I have 2 blankets": offer(item("2 blankets", "blanket", 2)),
    "عندي 50 قارورة ماء و20 بطانية جديدة، نقدر نوصلهم غدوة لباب الزوار.": offer(
        item("50 قارورة ماء", "water bottle", 50),
        item("20 بطانية جديدة", "blanket", 20, "new"),
        method="dropoff",
        location="باب الزوار",
        availability="غدوة",
    ),
    "I have 50 bottles of water and 20 new blankets to donate.": offer(
        item("50 bottles of water", "water bottle", 50),
        item("20 new blankets", "blanket", 20, "new"),
    ),
    "Je veux donner 4 couvertures neuves.": offer(
        item("4 couvertures neuves", "blanket", 4, "new")
    ),
    "عندي 7 couvertures neuves": offer(
        item("7 couvertures neuves", "blanket", 7, "new")
    ),
    "I have blankets for 7 households": offer(item("blankets", "blanket")),
    "I have ten new blankets and 3 tents and 2 coats to donate.": offer(
        item("ten new blankets", "blanket", 10, "new"),
        item("3 tents", "tent", 3),
        item("2 coats", "coat", 2),
    ),
    "I have 5 water and 2 strange tools and 4 sealed dressing": offer(
        item("5 water", "water", 5),
        item("2 strange tools", "strange tools", 2),
        item("4 sealed dressing", "sealed dressing", 4),
    ),
    "I have 5 new sealed dressing batch WB-7 expires 2028-03-07": offer(
        item(
            "5 new sealed dressing",
            "sealed dressing",
            5,
            "new",
            batch="WB-7",
            expiry_date="2028-03-07",
        )
    ),
    "I can donate ten new blankets and three new tents.": offer(
        item("ten new blankets", "blanket", 10, "new"),
        item("three new tents", "tent", 3, "new"),
    ),
    "I can donate 4 new blankets, I can deliver to Training Desk Friday morning.": offer(
        item("4 new blankets", "blanket", 4, "new"),
        method="dropoff",
        location="Training Desk",
        availability="Friday morning",
    ),
    "Actually, change blankets to 12": tool(
        "update_donation_draft", line=1, quantity=12
    ),
    "I can deliver to Training Desk tomorrow morning": tool(
        "update_donation_draft",
        method="dropoff",
        location="Training Desk",
        availability="tomorrow morning",
    ),
    "drop off at Test Desk tomorrow": tool(
        "update_donation_draft",
        method="dropoff",
        location="Test Desk",
        availability="tomorrow",
    ),
    "Update my profile. I have experience driving a van.": tool(
        "prepare_volunteer_profile", skill="driving"
    ),
    "I am unavailable from 2027-01-02 08:00 until 2027-01-03 17:30": tool(
        "prepare_availability_update",
        available=False,
        available_from="2027-01-02T08:00",
        available_until="2027-01-03T17:30",
    ),
    "I am unavailable until 2027-01-03 17:30": tool(
        "prepare_availability_update",
        available=False,
        available_until="2027-01-03T17:30",
    ),
    "Draft an assessment for HH-PRIVATE": tool("prepare_assessment_draft"),
    "Draft an assessment. Already received 2 blankets, still need 3 blankets.": tool(
        "prepare_assessment_draft",
        received="Already received 2 blankets",
        evidence="still need 3 blankets",
        product="blanket",
        quantity=3,
    ),
    "Draft a transfer of 4 blankets from Atlas depot to Amel depot": tool(
        "prepare_transfer_draft",
        product="blanket",
        evidence="4 blankets",
        quantity=4,
        source="Atlas depot",
        destination="Amel depot",
    ),
    "Draft a field report. I arrived at the receiving desk.": tool(
        "prepare_field_report"
    ),
}

app = FastAPI()


@app.post("/v1/chat/completions")
def chat(body: dict):
    prompt = body["messages"][0]["content"]
    text = body["messages"][-1]["content"]
    if prompt.startswith("Reply to this user"):
        content = prompt.split("Outcome: ")[-1]
    else:
        content = json.dumps(RESPONSES[text], ensure_ascii=False)
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}
