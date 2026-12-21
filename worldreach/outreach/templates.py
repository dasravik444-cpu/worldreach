"""The words we send. Plain text, short, no links, no images, no prices, no tracking: what reaches inboxes and gets
answered.

What we sell (marketing/brochure.json): the follow-up a local business never has time for, done for it from its own
customer list - win back customers who stopped coming, remind the ones who are due, chase missed payments politely,
and ask happy customers for a Google review.

Each kind of business gets its own words (GROUPS). Every e-mail is put together from a few interchangeable
sentences, chosen per business by its key, so a business always gets the same wording while two businesses rarely
get identical e-mails (identical mass mail is what spam filters look for).

A text can be replaced in config/outreach.toml under [texts] (first, follow_ups, subjects, footer, auto_reply,
whatsapp_cold, whatsapp_opted_in) and [hooks] (pain / what per group). Placeholders: PLACEHOLDERS below.

Honesty rules for these texts: no invented numbers or clients, no "guarantee", nothing offered in return for a
review, and the example sums say "if" (they are sums, not results).
"""
from __future__ import annotations

import hashlib
import re
import string

from leadgen.country import PACKS

# ----------------------------------------------------------------------------------------------- per business type
GROUPS: dict[str, dict] = {
    # Relaunch (Ravik, 11 Dec 2026): one offer per e-mail - bringing customers back ("retention") or ads - in under
    # 90 words. "math" is the new fact of follow-up 1, "fact" the new fact of follow-up 2.
    "fitness": {
        "audience": "gyms and studios", "people": "members", "topic": "winning back past members", "offer": "retention",
        "subjects": ["past members of {business}", "{business}: members who stopped coming",
                     "a question about {business}"],
        "pain": ["Most gyms have a list of members who quietly stopped coming.",
                 "Every studio has members who meant to come back and never did."],
        "what": "We write to them for you, a few friendly messages from your own member list, and some come back.",
        "math": "if {business} has 300 past members and only 5 in 100 return, that is 15 memberships",
        "fact": "It runs from the member list you already have: nothing to install, and you approve every message "
                "before it goes out.",
    },
    "sports": {
        "audience": "sports clubs and venues", "people": "players", "topic": "bringing back past players",
        "offer": "retention",
        "subjects": ["past players at {business}", "{business}: players who stopped booking",
                     "a question about {business}"],
        "pain": ["Most clubs and venues have players who booked a few times, enjoyed it, and drifted away.",
                 "Every club has members and teams who meant to renew and never did."],
        "what": "We invite them back for you, a few friendly messages from your own booking list.",
        "math": "if {business} has 400 past players and 5 in 100 book again, that is 20 bookings",
        "fact": "It runs from your own booking or member list: nothing to install, and you approve every message "
                "first.",
    },
    "martial": {
        "audience": "martial arts schools", "people": "students", "topic": "bringing back past students",
        "offer": "retention",
        "subjects": ["past students of {business}", "{business}: students who stopped training",
                     "a question about {business}"],
        "pain": ["Most schools have students who stopped after a few months, and parents who meant to renew.",
                 "Every school loses students between belts."],
        "what": "We write to them and their parents for you, a few friendly messages from your own list.",
        "math": "if {business} has 200 past students and only 5 in 100 return, that is 10 students back on the mat",
        "fact": "It runs from your own student list: nothing to install, and you approve every message first.",
    },
    "salon": {
        "audience": "salons and spas", "people": "clients", "topic": "bringing back overdue clients",
        "offer": "retention",
        "subjects": ["clients of {business} who are overdue", "{business}: empty chairs", "a question about {business}"],
        "pain": ["Most salons have happy clients who simply never got round to rebooking.",
                 "A client who is two weeks overdue rarely calls first."],
        "what": "We send them a friendly reminder for you, from your own client list, when they are due.",
        "math": "if {business} has 400 clients who have not been in for three months and 8 in 100 rebook, that is 32 "
                "appointments",
        "fact": "It runs from your own booking list: nothing to install, and you approve every message first.",
    },
    "food": {
        "audience": "restaurants and cafes", "people": "guests", "topic": "bringing past guests back",
        "offer": "retention",
        "subjects": ["past guests of {business}", "{business}: guests who came once", "a question about {business}"],
        "pain": ["Most restaurants have guests who came once, liked it, and were never invited back.",
                 "A first visit is the expensive one; the second usually only needs an invitation."],
        "what": "We send that invitation for you, from the guest list you already have.",
        "math": "if {business} has 1,000 past guests on its lists and 4 in 100 book again, that is 40 tables",
        "fact": "It runs from your booking or ordering list: nothing to install, and you approve every message first.",
    },
    "hotel": {
        "audience": "hotels and guesthouses", "people": "guests", "topic": "direct rebookings from past guests",
        "offer": "retention",
        "subjects": ["past guests of {business}", "{business}: direct bookings from past guests",
                     "a question about {business}"],
        "pain": ["Once guests check out, nobody writes to them, and many return through a booking site that takes "
                 "a commission."],
        "what": "We invite your past guests to book direct, from your own guest list.",
        "math": "if {business} writes to 500 past guests and 3 in 100 book direct, that is 15 stays without a "
                "booking-site commission",
        "fact": "It runs from your own guest list: nothing to install, and you approve every message first.",
    },
    "pets": {
        "audience": "groomers and pet services", "people": "clients", "topic": "rebooking overdue clients",
        "offer": "retention",
        "subjects": ["clients of {business} who are overdue", "{business}: rebooking reminders",
                     "a question about {business}"],
        "pain": ["Most pet owners mean to rebook every six weeks and remember after ten."],
        "what": "We send them a friendly reminder for you when their pet is due, from your own client list.",
        "math": "if {business} has 300 clients who are overdue and 10 in 100 rebook, that is 30 appointments",
        "fact": "It runs from your own client list: nothing to install, and you approve every message first.",
    },
    "auto": {
        "audience": "garages and detailers", "people": "customers", "topic": "service reminders",
        "offer": "retention",
        "subjects": ["customers of {business} who are due", "{business}: service reminders",
                     "a question about {business}"],
        "pain": ["Most drivers forget when the next service is due and go wherever is nearest."],
        "what": "We remind your past customers for you when they are due, from your own customer list.",
        "math": "if {business} has 600 customers who are due and 5 in 100 book, that is 30 jobs",
        "fact": "It runs from your own customer list: nothing to install, and you approve every message first.",
    },
    "home": {
        "audience": "home service businesses", "people": "customers", "topic": "more local enquiries from ads",
        "offer": "ads",
        "subjects": ["new enquiries for {business}", "{business}: local search ads", "a question about {business}"],
        "pain": ["When a pipe bursts or the heating fails, people call whoever comes up first on Google."],
        "what": "We run Google and Facebook ads for you, shown only to people nearby who need your service now.",
        "math": "on average about 8 in 100 people who click a local search ad get in touch",
        "fact": "You choose the budget and approve every ad, and each month you see what it cost and how many people "
                "got in touch.",
    },
    "retail": {
        "audience": "local shops", "people": "customers", "topic": "bringing past customers back to the shop",
        "offer": "retention",
        "subjects": ["past customers of {business}", "{business}: customers who came once",
                     "a question about {business}"],
        "pain": ["Most shops have customers who bought once, loved it, and were never invited back."],
        "what": "We invite them back for you before the dates that matter, from your own customer list.",
        "math": "if {business} has 800 past customers and 4 in 100 come back, that is 32 sales",
        "fact": "It runs from your own customer list: nothing to install, and you approve every message first.",
    },
    "events": {
        "audience": "photographers and event venues", "people": "clients", "topic": "referrals from past clients",
        "offer": "retention",
        "subjects": ["past clients of {business}", "{business}: referrals from past clients",
                     "a question about {business}"],
        "pain": ["Most of your next bookings come from past clients and their friends, but nobody writes to them "
                 "after the event."],
        "what": "We stay in touch with them for you and ask, kindly, for a referral.",
        "math": "if {business} writes to 300 past clients and 3 in 100 send a friend, that is 9 bookings",
        "fact": "It runs from your own client list: nothing to install, and you approve every message first.",
    },
    "learning": {
        "audience": "schools and tutors", "people": "students", "topic": "bringing past students back",
        "offer": "retention",
        "subjects": ["past students of {business}", "{business}: students who stopped", "a question about {business}"],
        "pain": ["Most schools have students who stopped after a term and parents who forgot to re-enrol."],
        "what": "We write to them for you before each new term, from your own student list.",
        "math": "if {business} has 200 past students and 5 in 100 return, that is 10 students back",
        "fact": "It runs from your own student list: nothing to install, and you approve every message first.",
    },
    "realestate": {
        "audience": "real estate agents", "people": "clients", "topic": "more local leads from ads",
        "offer": "ads",
        "subjects": ["new leads for {business}", "{business}: sellers nearby", "a question about {business}"],
        "pain": ["Most homeowners who plan to sell look online long before they call an agent."],
        "what": "We run Google and Facebook ads for you, shown only to homeowners in your area.",
        "math": "on average about 8 in 100 people who click a local search ad get in touch",
        "fact": "You choose the budget and approve every ad, and each month you see what it cost and how many people "
                "got in touch.",
    },
    "leisure": {
        "audience": "leisure venues", "people": "guests", "topic": "bringing past guests back",
        "offer": "retention",
        "subjects": ["past guests of {business}", "{business}: guests who came once", "a question about {business}"],
        "pain": ["Most guests had a great time, meant to come back with friends, and never did."],
        "what": "We invite them back for you before birthdays and holidays, from your own booking list.",
        "math": "if {business} has 1,000 past guests and 3 in 100 book again, that is 30 bookings",
        "fact": "It runs from your own booking list: nothing to install, and you approve every message first.",
    },
    # ---- Added 17 Dec 2026: offices that win clients by phone, e-mail and proposals (brochure page 2, the 21
    # automations). One automation per e-mail, the one that kind of business feels most.
    "legal": {
        "audience": "law firms", "people": "clients", "topic": "answering every new enquiry first",
        "offer": "enquiries",
        "subjects": ["new enquiries at {business}", "{business}: after-hours enquiries", "a question about {business}"],
        "pain": ["Most people looking for a lawyer contact two or three firms and hire the one that answers first.",
                 "An enquiry that comes in at 7 pm usually hires whichever firm replies first the next morning."],
        "what": "We set up an AI receptionist that answers calls and web enquiries day and night and books the "
                "consultation in your calendar.",
        "math": "if {business} gets 40 enquiries a month and answers 4 more of them first, that is 4 more "
                "consultations a month",
        "fact": "It works with your phone number and calendar as they are, never gives legal advice, and you approve "
                "every word it says before it goes live.",
    },
    "accounting": {
        "audience": "accounting firms", "people": "clients", "topic": "chasing documents and late invoices",
        "offer": "onboarding",
        "subjects": ["client paperwork at {business}", "{business}: chasing documents", "a question about {business}"],
        "pain": ["Most firms lose hours every season chasing clients for documents, signatures and late invoices."],
        "what": "We set up automations that collect documents, send polite reminders and chase unpaid invoices for "
                "you.",
        "math": "if {business} spends 5 hours a week chasing clients, that is about 20 hours a month back",
        "fact": "It works with the tools you already use, and you approve every message before it goes out.",
    },
    "finance": {
        "audience": "insurance and mortgage brokers", "people": "clients", "topic": "old quotes and new enquiries",
        "offer": "reactivation",
        "subjects": ["old quotes at {business}", "{business}: enquiries that went quiet", "a question about {business}"],
        "pain": ["Most brokers have hundreds of old quotes and enquiries that never became clients.",
                 "Most enquiries go to the broker who calls back first."],
        "what": "We follow up those old leads for you with a few friendly messages, and reply to every new enquiry "
                "within a minute.",
        "math": "if {business} has 500 old quotes and 2 in 100 come back, that is 10 new clients",
        "fact": "It runs from the list you already have, and you approve every message before it goes out.",
    },
    "agency": {
        "audience": "agencies and consultancies", "people": "clients", "topic": "proposals and client onboarding",
        "offer": "proposals",
        "subjects": ["proposals at {business}", "{business}: from call to signed client", "a question about {business}"],
        "pain": ["Most agencies spend hours on proposals and onboarding that look almost the same every time."],
        "what": "We build an AI system that turns your notes from a sales call into a personal proposal page, then "
                "onboards the client by itself.",
        "math": "if {business} writes 8 proposals a month at 3 hours each, that is about 20 hours back every month",
        "fact": "It is built around the tools you already use, and nothing goes to a client before you approve it.",
    },
    "recruitment": {
        "audience": "recruitment agencies", "people": "candidates", "topic": "outreach to hiring managers",
        "offer": "outreach",
        "subjects": ["new clients for {business}", "{business}: outreach to hiring managers",
                     "a question about {business}"],
        "pain": ["Most recruiters spend their mornings on outreach a system could do for them."],
        "what": "We set up an outreach system that finds hiring managers and follows them up personally on LinkedIn "
                "and e-mail, with your approval.",
        "math": "if it saves each recruiter at {business} an hour a day, that is about 20 hours a month each",
        "fact": "Every message is written in your voice and you approve it, so nothing goes out that you would not "
                "send yourself.",
    },
    "property": {
        "audience": "property managers and letting agents", "people": "tenants", "topic": "answering every call",
        "offer": "receptionist",
        "subjects": ["missed calls at {business}", "{business}: after-hours calls", "a question about {business}"],
        "pain": ["Tenants and landlords call at all hours, and a missed call easily becomes a complaint or a lost "
                 "landlord."],
        "what": "We set up an AI receptionist that answers calls and messages day and night, logs repair requests and "
                "books viewings.",
        "math": "if {business} misses 10 calls a week, that is about 40 people a month who now get an answer",
        "fact": "It works with your phone number as it is, and you approve how it answers before it goes live.",
    },
    "design": {
        "audience": "architects and design studios", "people": "clients", "topic": "new enquiries and proposals",
        "offer": "proposals",
        "subjects": ["new enquiries at {business}", "{business}: from enquiry to proposal",
                     "a question about {business}"],
        "pain": ["Most studios answer new enquiries late in the evening, when the client has already called someone "
                 "else."],
        "what": "We set up a system that replies to every enquiry at once, books the first call, and turns your notes "
                "into a proposal page.",
        "math": "if {business} gets 20 enquiries a month and wins 2 more of them, that is 2 more projects",
        "fact": "It is built around the tools you already use, and nothing goes to a client before you approve it.",
    },
    # Added 19 Dec 2026 (the owner: "every kind of business on the map").
    "tech": {
        "audience": "software and IT companies", "people": "clients", "topic": "new enquiries and proposals",
        "offer": "proposals",
        "subjects": ["new enquiries at {business}", "{business}: from first call to signed client",
                     "a question about {business}"],
        "pain": ["Most IT firms lose hours every week writing proposals and chasing enquiries that look much alike."],
        "what": "We build an AI system that replies to new enquiries at once and turns your call notes into a "
                "proposal, ready for you to check.",
        "math": "if {business} writes 6 proposals a month at 3 hours each, that is about 15 hours back every month",
        "fact": "It is built around the tools you already use, and nothing goes to a client before you approve it.",
    },
    "office": {
        "audience": "engineering and business service firms", "people": "clients", "topic": "quotes and enquiries",
        "offer": "proposals",
        "subjects": ["quotes at {business}", "{business}: enquiries and quotes", "a question about {business}"],
        "pain": ["Most firms answer new enquiries and write quotes in the evening, after the client has asked "
                 "someone else."],
        "what": "We set up a system that answers every enquiry at once and drafts the quote from your notes for you "
                "to check.",
        "math": "if {business} gets 20 enquiries a month and wins 2 more of them, that is 2 more jobs a month",
        "fact": "It works with the tools you already use, and nothing goes to a client before you approve it.",
    },
    "logistics": {
        "audience": "moving, storage and rental companies", "people": "customers", "topic": "answering every quote "
        "request", "offer": "speed",
        "subjects": ["quote requests at {business}", "{business}: answering new enquiries",
                     "a question about {business}"],
        "pain": ["People who need a mover, a unit or a rental usually ask two or three companies and book the first "
                 "that answers."],
        "what": "We set up a system that answers every call and quote request within a minute, day and night.",
        "math": "if {business} gets 40 quote requests a month and wins 4 more of them, that is 4 more jobs a month",
        "fact": "It works with your phone number and tools as they are, and you approve every message before it goes "
                "live.",
    },
    "default": {
        "audience": "local businesses", "people": "customers", "topic": "bringing past customers back",
        "offer": "retention",
        "subjects": ["past customers of {business}", "{business}: customers who came once",
                     "a question about {business}"],
        "pain": ["Most local businesses have happy customers who simply never came back."],
        "what": "We write to them for you, a few friendly messages from your own customer list.",
        "math": "if {business} has 500 past customers and 5 in 100 come back, that is 25 sales",
        "fact": "It runs from your own customer list: nothing to install, and you approve every message first.",
    },
}

# Our category keys (config/shared/categories.toml) -> the wording group.
_GROUP_WORDS = {
    # Exact keys of the kinds added on 17 Dec 2026 first (a plain word match would file "accounting" under "auto").
    "legal": ("legal",),
    "accounting": ("accounting",),
    "finance": ("insurance_finance",),
    "agency": ("agency",),
    "recruitment": ("recruitment",),
    "property": ("property",),
    "design": ("design_build",),
    "tech": ("tech",),
    "office": ("office",),
    "logistics": ("logistics",),
    "sports": ("sports_club", "football", "soccer", "tennis", "padel"),
    "martial": ("martial", "karate", "judo", "taekwondo", "jiu"),
    "fitness": ("gym", "fitness", "yoga", "pilates", "studio", "dance", "crossfit", "boxing", "climb", "swim"),
    "salon": ("salon", "barber", "beauty", "nail", "spa", "hair", "tattoo", "massage", "lash", "brow"),
    "food": ("restaurant", "cafe", "coffee", "bar", "pub", "bakery", "ice_cream", "dessert", "food"),
    "hotel": ("hotel", "guest", "bnb", "hostel", "motel", "inn", "resort", "lodg"),
    "pets": ("pet", "vet", "groom", "kennel"),
    "auto": ("auto", "garage", "car_wash", "car", "detail", "tire"),
    "home": ("home_services", "trades", "plumb", "electric", "hvac", "roof", "landscap", "cleaning"),
    "retail": ("retail", "florist", "boutique", "jewel", "gift"),
    "events": ("events", "photo", "wedding", "venue"),
    "learning": ("learning", "school", "tutor"),
    "realestate": ("realestate", "real_estate", "realtor"),
    "leisure": ("leisure", "escape", "bowling", "golf", "trampoline"),
}


_EXACT = {"legal", "accounting", "finance", "agency", "recruitment", "property", "design", "tech", "office",
          "logistics"}


def category_group(key: str) -> str:
    k = (key or "").lower()
    for group in _EXACT:
        if k in _GROUP_WORDS[group]:
            return group
    for group, words in _GROUP_WORDS.items():
        if group in _EXACT:
            continue
        if any(w in k for w in words):
            return group
    return "default"


# ------------------------------------------------------------------------------- the offer, chosen per business
# What the business's own website shows (leadgen/enrich/extract.py, the "Signals" column) decides which ONE
# automation the e-mail offers, and the first line then says what we saw - a true, checkable fact about that business,
# which is what gets cold e-mails answered (research 17 Dec 2026). Nothing is claimed that was not seen.
OFFERS: dict[str, dict] = {
    "receptionist": {
        "topic": "answering every call", "offer": "receptionist",
        "subjects": ["calls to {business}", "{business}: calls after hours", "a question about {business}"],
        "pain": ["When a call goes to voicemail, most people simply call the next business on the list."],
        "what": "We set up an AI receptionist that answers every call and message day and night and books the "
                "appointment for you.",
        "math": "if {business} misses 5 calls a week and 1 in 3 would have booked, that is about 7 bookings a month",
        "fact": "It works with your phone number and calendar as they are, and you approve how it answers before it "
                "goes live.",
    },
    "speed": {
        "topic": "answering every enquiry first", "offer": "speed",
        "subjects": ["enquiries from your ads", "{business}: replying to new enquiries", "a question about {business}"],
        "pain": ["People who click an ad usually contact two or three businesses and choose the one that answers "
                 "first."],
        "what": "We set up a system that replies to every new enquiry within a minute, by text, e-mail or a call, day "
                "and night.",
        "math": "if {business} gets 40 enquiries a month and answers 4 more of them first, that is 4 more customers "
                "a month",
        "fact": "It works with the tools you already use, and you approve every message before it goes live.",
    },
    "website": {
        "topic": "a website that takes bookings", "offer": "website",
        "subjects": ["a website for {business}", "{business} online", "a question about {business}"],
        "pain": ["Most people look a business up online before they call, and many move on when there is no website."],
        "what": "We build a fast website for {business} with an assistant that answers questions and takes bookings, "
                "and look after it for you.",
        "math": "if 300 people a month look {business} up and 2 in 100 more get in touch, that is 6 new customers a "
                "month",
        "fact": "You approve every page before it goes live, and your phone number and e-mail stay as they are.",
    },
}
# The lines that say what we saw. Only ever used when the matching signal is in the lead's Signals.
SEEN = {
    "receptionist": ["I was on the {business} website and couldn't see a way to book online, so I guess most "
                     "bookings come by phone.",
                     "I looked at the {business} website and couldn't find online booking, so I guess people "
                     "mostly call."],
    "speed": ["I noticed {business} advertises online, so new enquiries probably come in at all hours.",
              "I saw that {business} runs online ads, so I guess enquiries arrive at all hours."],
    "website": ["I looked {business} up and couldn't find a website.",
                "When I looked {business} up, I couldn't find a website for it."],
}
# Kinds of business where a missed call is a lost booking: they get the receptionist when no online booking is seen.
CALL_GROUPS = {"home", "legal", "property", "auto", "pets", "realestate", "design", "finance", "logistics"}


def offer_for(lead, o: dict | None = None) -> str:
    """The automation the first e-mail offers this business: one of OFFERS, or "" for its kind's own offer.
    [email] signal_offers = false in config/outreach.toml switches the choice off."""
    if o is not None and not (o.get("email") or {}).get("signal_offers", True):
        return ""
    group = category_group(lead.category_key)
    signals = (lead.signals or "").lower()
    domains = {e.rsplit("@", 1)[-1].lower() for e in lead.emails if "@" in e}
    from .leads import FREE_MAIL

    if not (lead.website or "").strip() and domains and domains <= FREE_MAIL:
        return "website"                 # no website anywhere, and a gmail-type address: really none
    if "runs " in signals and " ads" in signals and "live chat on website" not in signals:
        return "speed"
    if "no online booking seen" in signals and group in CALL_GROUPS:
        return "receptionist"
    return ""


# ------------------------------------------------------------------------------------------------- the e-mails
EN = {
    "first": """{greeting}

{intro}

{pain} {what}

{cta}

{sender_first}
{footer}""",
    # Relaunch (11 Dec 2026): two follow-ups, each adding one new fact, each ending with the same easy question.
    "follow_ups": [
        """{greeting}

A quick follow-up on my note about {topic}. In plain numbers: {math}.

Shall I send the 3-page overview?

{sender_first}
{footer}""",
        """{greeting}

Last note from me. {fact} If it's worth a look for {business} this year, reply "yes" and I'll send the 3-page overview. If not, I won't write again.

{sender_first}
{footer}""",
    ],
    # The same follow-ups when the 3-page overview was attached to the first e-mail ([email] attachment).
    "follow_ups_attached": [
        """{greeting}

A short follow-up on my note about {topic}. In plain numbers: {math}. We also run Google, Facebook, Instagram and WhatsApp ads.

{cta2} If not, this is my last note.

{sender_first}
{footer}""",
        """{greeting}

Last note from me. If {topic} is not a priority for {business} right now, no problem at all, and I won't write again. If it is, reply "yes" and we'll find 5 minutes for a call; the 3-page overview is attached.

All the best,
{sender_first}
{footer}""",
        """{greeting}

I said I would not write again, so only this: the offer stands whenever {topic} becomes a priority for {business}. A one-word reply is enough.

{sender_first}
{footer}""",
    ],
    "intro_usp": ['I came across {business} and liked this line on your website: "{usp}".',
                  'I was reading about {business}, and this line on your website stayed with me: "{usp}".'],
    "intro_plain": ["I came across {business} while looking at {audience} in {place}.",
                    "I found {business} while going through {audience} in {place}.",
                    "{business} came up while I was looking at {audience} in {place}."],
    "intro_noplace": ["I came across {business} while looking at {audience}.",
                      "{business} came up while I was looking at {audience}."],
    "cta": ["Shall I send the 3-page overview?"],
    "cta_attached": ['I have attached a 3-page overview. Would a 5-minute call be worth it? A one-word "yes" is enough.',
                     'The 3-page overview is attached. Shall we have a quick 5-minute call? Just reply "yes".',
                     'A 3-page overview is attached. Would a 5-minute call be useful? A reply with "yes" is all it '
                     'takes.'],
    # The follow-ups carry the overview too (owner, 20 Dec 2026), also in conversations whose first e-mail had none.
    "cta2_attached": ['The 3-page overview is attached. Would a 5-minute call be worth it?',
                      'The 3-page overview is attached. Shall we have a quick 5-minute call this week? A "yes" is enough.'],
    # What we also do: online ads (marketing/brochure.json). One short sentence, no price, no promise.
    "ads": ["We can also run your Google, Facebook, Instagram or WhatsApp ads to bring in new customers.",
            "If you want new customers as well, we also run Google, Facebook, Instagram and WhatsApp ad campaigns.",
            "And for new customers, we can run your Google, Facebook, Instagram or WhatsApp ads too."],
    "cta2": ["Shall I send the 3-page overview?"],
    "greeting_named": ["Hi {first_name},"],
    "greeting_team": ["Hello,", "Hi there,", "Hello {business} team,"],
    # The end of every e-mail. US and Canadian law ask for the sender's postal address and a way to say no in every
    # sales e-mail; the UK and EU ask to say who writes, where the address came from and how to object.
    "footer": """{sender_business}{phone_line}
{address_line}{source_line}Not interested? Reply "no" and I won't write again.""",
    "source_line": 'I found this address on your website or public listing; reply "delete" and I erase it. ',
    "offer_line": "This e-mail is a business offer from {sender_business}. ",
    # To a business that answered "yes" / "send details": the overview, at once, in the same conversation.
    "auto_reply": """{greeting}

Thanks for getting back to me. As you asked, the 3-page overview is attached: what we would set up for {business}, what the messages look like, and the online ads we can run for you.

The most relevant answer for {business}, what we would set up first and what it would change for you, is easiest to give on a quick 5-minute call. {call_line}{booking_line}

{sender_first}
{sender_business}""",
    "whatsapp_cold": ("Hello {business} team, this is {sender_first} from {sender_business}. We help {audience} bring "
                      "back past {people} and collect Google reviews, done for you from your own list. May I send a "
                      "3-page overview? If you'd rather not hear from us, reply STOP."),
    "whatsapp_opted_in": ("Hi {first_name_or_there}, this is {sender_first} from {sender_business} - thanks for your "
                          "reply to my e-mail about {business}. Happy to answer any questions here, or to set up a "
                          "short call whenever suits you."),
}
LANGS = {"en": EN}

PLACEHOLDERS = {"ads", "greeting", "intro", "pain", "what", "math", "fact", "topic", "cta", "cta2", "business", "first_name",
                "first_name_or_there", "audience", "people", "place", "usp", "sender_name", "sender_first",
                "sender_business", "sender_phone", "sender_address", "sender_website", "footer", "phone_line",
                "call_line", "address_line", "source_line", "booking_line", "whatsapp_line"}


class _Keep(dict):
    def __missing__(self, key):          # an unknown {placeholder} stays visible (the lint then refuses the e-mail)
        return "{" + key + "}"


def render(template: str, ctx: dict) -> str:
    text = str(template).format_map(_Keep(ctx))
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def unknown_placeholders(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(str(template)) if f} - PLACEHOLDERS


def pick(options, seed: str) -> str:
    """The same choice for the same business every time; different businesses get different ones."""
    if isinstance(options, str):
        return options
    if not options:
        return ""
    return options[int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16) % len(options)]


def tidy_address(text: str) -> str:
    """The postal address as typed in the settings, on one line, tidily."""
    parts = [re.sub(r"\s+", " ", p).strip(" ,") for p in re.split(r"[\n,]+", text or "")]
    out = ", ".join(p for p in parts if p)
    return string.capwords(out, " ") if out and out == out.lower() else out


def texts(o: dict, lang: str = "en") -> dict:
    """The language's texts with the owner's replacements ([texts] in config/outreach.toml)."""
    return {**LANGS.get(lang, EN), **{k: v for k, v in (o.get("texts") or {}).items() if v}}


def group_words(o: dict, group: str) -> dict:
    return {**GROUPS["default"], **GROUPS.get(group, {}), **((o.get("hooks") or {}).get(group) or {})}


def words_for(lead, o: dict) -> tuple[str, dict]:
    """(the offer, the words) for one business: its kind's words, or the offer its website signals call for."""
    group = category_group(lead.category_key)
    g = group_words(o, group)
    offer = offer_for(lead, o)
    if offer:
        g = {**g, **OFFERS[offer]}
    return offer or g.get("offer", "retention"), g


def context(lead, o: dict, *, mailbox_name: str = "") -> dict:
    """Everything a template can use for one lead. o = the outreach config."""
    pack = PACKS.get(lead.country or "US", PACKS["US"])
    t = texts(o, pack.language)
    s = o["sender"]
    offer, g = words_for(lead, o)
    seed = lead.key
    name = (mailbox_name or s.get("name") or "").strip()
    first = lead.first_name
    usp = re.sub(r"\s+", " ", lead.usp or "").strip().rstrip(".!?").replace('"', "'")
    place = (lead.city or lead.area or "").strip()
    address = tidy_address(s.get("postal_address", ""))
    phone = str(s.get("phone") or "").strip()
    ctx = {
        "business": lead.business, "first_name": first, "first_name_or_there": first or "there",
        "audience": g["audience"], "people": g["people"], "topic": g["topic"], "place": place, "usp": usp,
        "sender_name": name, "sender_first": name.split(" ")[0] if name else "",
        "sender_business": str(s.get("business") or "").strip(), "sender_phone": phone,
        "sender_address": address, "sender_website": str(s.get("website") or "").strip(),
        "phone_line": f"\nWhatsApp / phone: {phone}" if phone else "",
        "address_line": f"{address}\n\n" if address else "\n",
        "booking_line": "", "whatsapp_line": f", or message me on WhatsApp: {phone}" if phone else "",
        # The call close (Ravik, 19 Dec 2026): his number from the settings, or a short Google Meet.
        "call_line": (f"You can call or WhatsApp me on {phone} whenever suits you, or if you are free, we can do a short Google "
                      "Meet instead: just reply with a time." if phone else
                      "If you are free, we can do it by phone or a short Google Meet: just reply with a time that "
                      "suits you."),
    }
    if s.get("booking_link"):
        ctx["booking_line"] = f" You can pick a time here: {s['booking_link']}"
    ctx["greeting"] = render(pick(t["greeting_named"] if first else t["greeting_team"], seed + "|g"), ctx)
    if offer_for(lead, o) in SEEN:            # what we saw on (or missing from) their website, and only then
        ctx["intro"] = render(pick(SEEN[offer], seed + "|i"), ctx)
    elif usp and 20 <= len(usp) <= 90:          # a longer line would take the e-mail over 90 words
        ctx["intro"] = render(pick(t["intro_usp"], seed + "|i"), ctx)
    else:
        ctx["intro"] = render(pick(t["intro_plain"] if place else t["intro_noplace"], seed + "|i"), ctx)
    ctx["pain"] = render(pick(g["pain"], seed + "|p"), ctx)
    ctx["what"] = render(g["what"], ctx)
    ctx["math"] = render(g["math"], ctx)
    ctx["fact"] = render(g.get("fact") or GROUPS["default"]["fact"], ctx)
    attached = first_attachment(o)
    ctx["ads"] = render(pick(t["ads"], seed + "|a"), ctx)
    ctx["cta"] = render(pick(t["cta_attached" if attached else "cta"], seed + "|c"), ctx)
    ctx["cta2"] = render(pick(t["cta2_attached" if attached or follow_up_attachment(o) else "cta2"], seed + "|c2"), ctx)
    rules = pack.rules
    source = t["source_line"] if rules.privacy_notice else (t["offer_line"] if rules.postal_address_required else "")
    ctx["source_line"] = (render(source, ctx) + " ") if source else ""
    ctx["footer"] = render(t["footer"], ctx)
    return ctx


def first_attachment(o: dict) -> bool:
    """Does the first e-mail carry the 3-page overview ([email] attachment in config/outreach.toml)?"""
    return bool(str((o.get("email") or {}).get("attachment") or "").strip())


def follow_up_attachment(o: dict) -> bool:
    """Do the follow-ups carry the 3-page overview ([email] attach_follow_ups)? The owner (21 Dec 2026): yes, also
    when the first e-mail had none."""
    return bool((o.get("email") or {}).get("attach_follow_ups"))


def subject_for(lead, o: dict) -> str:
    pack = PACKS.get(lead.country or "US", PACKS["US"])
    t = texts(o, pack.language)
    options = t.get("subjects") or words_for(lead, o)[1]["subjects"]
    return pack.rules.subject_prefix + render(pick(options, lead.key + "|s"), {"business": lead.business})


def first_email(lead, o: dict, *, mailbox_name: str = "") -> tuple[str, str]:
    ctx = context(lead, o, mailbox_name=mailbox_name)
    return subject_for(lead, o), render(texts(o, PACKS.get(lead.country or "US", PACKS["US"]).language)["first"], ctx)


def follow_up(lead, o: dict, n: int, *, mailbox_name: str = "") -> str:
    """The n-th follow-up (1 = the first one)."""
    ctx = context(lead, o, mailbox_name=mailbox_name)
    t = texts(o, PACKS.get(lead.country or "US", PACKS["US"]).language)
    options = t["follow_ups_attached" if (first_attachment(o) or follow_up_attachment(o)) and not (o.get("texts") or {}).get("follow_ups")
                else "follow_ups"]
    return render(options[min(n - 1, len(options) - 1)], ctx)


def auto_reply(lead, o: dict, *, mailbox_name: str = "") -> str:
    ctx = context(lead, o, mailbox_name=mailbox_name)
    return render(texts(o)["auto_reply"], ctx)


def whatsapp_text(lead, o: dict, reason: str) -> str:
    ctx = context(lead, o)
    return render(texts(o)["whatsapp_opted_in" if reason == "opted_in" else "whatsapp_cold"], ctx)
