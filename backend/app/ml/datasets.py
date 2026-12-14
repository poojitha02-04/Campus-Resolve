"""Curated, deduplicated datasets for 6-category classification and 3-class priority ML models."""

import csv
import os
import re
from typing import List, Tuple

TARGET_CATEGORIES = ["Hostel", "Infrastructure", "Academics", "Transport", "Canteen", "Other"]
TARGET_PRIORITIES = ["Low", "Medium", "High"]

LEGACY_TO_SIX_CATEGORY = {
    "Hostel": "Hostel",
    "Infrastructure": "Infrastructure",
    "IT Support": "Infrastructure",
    "Academic": "Academics",
    "Examination": "Academics",
    "Library": "Academics",
    "Transport": "Transport",
    "Administration": "Other",
    "Fees": "Other",
    "Security": "Other",
}


def template_signature(text: str) -> str:
    """Normalize numbers, dates, block letters, and subject placeholders to detect template clones."""
    t = text.lower().strip()
    t = re.sub(r"\b\d+/\d+/\d+\b", "<DATE>", t)
    t = re.sub(r"\b[a-d]\s+block\b", "<BLOCK> block", t)
    t = re.sub(r"\bblock\s+[a-d]\b", "block <BLOCK>", t)
    t = re.sub(r"\b[a-d]\d{2,4}\b", "<ROOM>", t)
    t = re.sub(r"\b\d+\b", "<NUM>", t)
    t = re.sub(r"\s+", " ", t)
    return t


# Additional diverse samples covering all 6 categories (especially Canteen & Other)
EXTRA_CATEGORY_SAMPLES: List[Tuple[str, str]] = [
    # Hostel
    ("Hot water geyser in hostel bathroom has stopped working since last week", "Hostel"),
    ("Hostel room ceiling fan makes loud noise and sparks occasionally", "Hostel"),
    ("Drinking water purifier on hostel second floor is leaking", "Hostel"),
    ("Washrooms in boys hostel wing B are unhygienic and lack regular cleaning", "Hostel"),
    ("Hostel warden has not approved my room change request for medical reasons", "Hostel"),
    ("Mosquitoes and pests inside hostel rooms due to broken window mesh", "Hostel"),
    ("Hostel laundry area drainage is blocked and overflowing", "Hostel"),
    ("Hostel WiFi router keeps disconnecting every evening during study hours", "Hostel"),
    ("Broken bed frame and cupboard latch in hostel room 204", "Hostel"),
    ("Hostel main gate lighting is out at night making entry unsafe", "Hostel"),
    ("Power backup generator in girls hostel fails during night power cuts", "Hostel"),
    ("Warden office is unresponsive to urgent hostel maintenance tickets", "Hostel"),
    ("Common room television and indoor sports equipment in hostel are damaged", "Hostel"),
    ("Water seepage on hostel wall near electrical switchboard", "Hostel"),
    ("Hostel curfew entry register process causes long queues after 8 PM", "Hostel"),
    # Infrastructure
    ("Classroom projector in lecture hall 302 is blurry and flickers", "Infrastructure"),
    ("Air conditioner in seminar hall is blowing warm air", "Infrastructure"),
    ("Broken desks and unstable benches in mechanical department room", "Infrastructure"),
    ("Campus elevator in main academic block gets stuck between floors", "Infrastructure"),
    ("Drinking water cooler near science block dispenses muddy water", "Infrastructure"),
    ("Restroom taps on third floor of engineering building are leaking continuously", "Infrastructure"),
    ("Campus WiFi signal is dead across computer lab wing", "Infrastructure"),
    ("Computer lab systems have outdated software and fail to boot", "Infrastructure"),
    ("Rainwater leaks through roof into auditorium seating area", "Infrastructure"),
    ("Streetlights along pathway between library and main gate are broken", "Infrastructure"),
    ("Wheelchair ramp near administrative block has cracked concrete", "Infrastructure"),
    ("Audio microphone system in conference hall stops working mid lecture", "Infrastructure"),
    ("Exhaust fans in chemistry laboratory are not functioning", "Infrastructure"),
    ("Parking shed roof sheet is loose and rattles dangerously in wind", "Infrastructure"),
    ("Smart board touch screen in room 108 is unresponsive", "Infrastructure"),
    # Academics
    ("Internal assessment marks are wrongly entered on the student portal", "Academics"),
    ("Course syllabus for Operating Systems has three units still uncovered", "Academics"),
    ("Re-evaluation result for last semester exam is still pending after six weeks", "Academics"),
    ("Attendance records show absent even when I attended morning lab", "Academics"),
    ("Hall ticket download link shows server error before final exam", "Academics"),
    ("Two core subject exams are scheduled on the exact same time slot", "Academics"),
    ("Faculty member cancelled five consecutive lectures without makeup classes", "Academics"),
    ("Project mentor has not reviewed our final year synopsis submission", "Academics"),
    ("Reference textbooks for fifth semester machine learning are unavailable in library", "Academics"),
    ("Digital library IEEE journal login fails for off-campus access", "Academics"),
    ("Lab practical manual and grading rubric were never shared on LMS", "Academics"),
    ("Duplicate fine charged on library card even though book was returned early", "Academics"),
    ("Question paper contained topics completely outside the prescribed syllabus", "Academics"),
    ("Assignment submission portal closed two hours ahead of announced deadline", "Academics"),
    ("Research lab access timings are too short for final year thesis work", "Academics"),
    # Transport
    ("College bus route 4 arrives forty minutes late every morning", "Transport"),
    ("Bus driver uses mobile phone and drives recklessly near highway", "Transport"),
    ("Students are forced to stand in overcrowded morning shuttle bus", "Transport"),
    ("Transport office changed bus pickup stop without prior SMS alert", "Transport"),
    ("Bus pass renewal counter is closed during posted afternoon hours", "Transport"),
    ("Air conditioning in college shuttle bus does not work during afternoon trips", "Transport"),
    ("Bus broke down midway twice this week leaving students stranded", "Transport"),
    ("No evening return bus scheduled for students attending late lab sessions", "Transport"),
    ("Bus conductor behaved rudely and refused valid semester bus pass", "Transport"),
    ("Emergency exit door handle on bus number 7 is jammed", "Transport"),
    ("Need additional bus stop near Metro station sector 18", "Transport"),
    ("Broken seat belts and torn seat cushions inside college transport van", "Transport"),
    ("Transport fee refund not processed after cancelling bus facility", "Transport"),
    ("GPS live bus tracking app shows incorrect location for route 2", "Transport"),
    ("Wheelchair step on campus shuttle bus is damaged", "Transport"),
    # Canteen
    ("Food served in the main campus canteen was stale and smelled sour", "Canteen"),
    ("Found an insect inside the samosa bought from the college cafeteria", "Canteen"),
    ("Canteen staff handles cooked snacks without gloves or hairnets", "Canteen"),
    ("Cafeteria counter overcharges above printed menu price for beverages", "Canteen"),
    ("Drinking water dispenser in the canteen is dirty and tastes strange", "Canteen"),
    ("Long waiting queues at canteen billing counter during lunch break", "Canteen"),
    ("Undercooked rice and cold curry served in student canteen today", "Canteen"),
    ("Canteen tables and floor are greasy and never wiped between batches", "Canteen"),
    ("Expired packaged juice bottles are being sold at the campus kiosk", "Canteen"),
    ("Canteen UPI payment failed but money deducted and staff refused refund", "Canteen"),
    ("Very limited vegetarian and healthy meal options in campus cafeteria", "Canteen"),
    ("Stray dogs roam around open food prep counter near canteen backyard", "Canteen"),
    ("Canteen closes early before 4 PM leaving evening batch students without food", "Canteen"),
    ("Plastic plates and spoons in canteen are washed poorly and reused", "Canteen"),
    ("Exhaust chimney in canteen kitchen fills dining hall with smoke", "Canteen"),
    ("Canteen tea vendor refuses to issue printed receipt for bulk order", "Canteen"),
    ("Spoiled milk used in cold coffee at campus café caused stomach upset", "Canteen"),
    ("Canteen seating capacity is too small and chairs are broken", "Canteen"),
    ("Cockroaches spotted near food storage shelves in main canteen", "Canteen"),
    ("Prices in campus cafeteria increased suddenly without committee approval", "Canteen"),
    ("Tap water near canteen handwash basin has no soap or paper towels", "Canteen"),
    ("Cafeteria refrigerator is malfunctioning leaving dairy products warm", "Canteen"),
    ("Staff at canteen juice stall spoke disrespectfully to students", "Canteen"),
    ("Food hygiene audit needed urgently for block C mini canteen", "Canteen"),
    ("Canteen dustbins overflow onto dining tables during peak lunch hours", "Canteen"),
    ("Leftover food from morning breakfast appears reheated and served at lunch", "Canteen"),
    ("Insufficient fans and ventilation inside crowded campus canteen", "Canteen"),
    ("Tea and snacks served in cracked dirty cups at campus canteen", "Canteen"),
    ("Canteen menu board does not display allergen or price information", "Canteen"),
    ("Stale bread and spoiled paneer used in canteen sandwiches", "Canteen"),
    # Other
    ("Bonafide certificate application submitted three weeks ago is still pending", "Other"),
    ("Duplicate fee payment deducted online and accounts office has not refunded", "Other"),
    ("Scholarship disbursement form was misplaced by administrative clerk", "Other"),
    ("Laptop stolen from campus reading area need CCTV footage review", "Other"),
    ("Unauthorized outsiders entering campus gate without ID verification", "Other"),
    ("Migration and character certificate delay is blocking my job joining", "Other"),
    ("Ragging and verbal harassment incident near main campus parking lot", "Other"),
    ("Tuition fee receipt not generated on portal after bank NEFT transfer", "Other"),
    ("Student ID card replacement request has been pending for two months", "Other"),
    ("Security guard at north gate misbehaved with parents during visit", "Other"),
    ("Incorrect late library or tuition fine applied to my student ledger", "Other"),
    ("Need lost and found desk support for missing wallet on campus", "Other"),
    ("Administrative office phone helpline never connects during working hours", "Other"),
    ("Education loan fee structure letter has wrong semester total", "Other"),
    ("CCTV cameras near bike parking area are switched off or broken", "Other"),
]


# Curated, balanced priority dataset (Low, Medium, High) spanning all 6 categories
PRIORITY_SAMPLES: List[Tuple[str, str]] = [
    # HIGH priority (safety, health, urgent exam/security/critical outages)
    ("Electrical short circuit and sparks from hostel ceiling fan near bed", "High"),
    ("Students fell ill after eating spoiled food with insects in campus canteen", "High"),
    ("Severe ragging and physical threat reported near main gate at night", "High"),
    ("No drinking water or electricity in girls hostel for past 48 hours", "High"),
    ("College bus driver driving dangerously fast and nearly crashed on highway", "High"),
    ("Ceiling plaster fell inside classroom 204 during ongoing lecture", "High"),
    ("Hall ticket missing one day before final university board examination", "High"),
    ("Laptop and original documents stolen from hostel room need urgent CCTV check", "High"),
    ("Fire alarm panel in chemistry lab is disconnected while gas leak smell persists", "High"),
    ("Exposed live electrical wire hanging beside drinking water cooler in block A", "High"),
    ("Emergency exit door in auditorium is chained and locked during crowded event", "High"),
    ("Bus brake failure forced emergency stop on bridge during morning commute", "High"),
    ("Expired and moldy dairy products sold in canteen causing food poisoning", "High"),
    ("Hostel bathroom ceiling leaking onto main electrical distribution box", "High"),
    ("Outsiders entered hostel premises late at night threatening students", "High"),
    ("Final semester degree certificate error blocking immediate job onboarding tomorrow", "High"),
    ("Hospitalization required after contaminated water in hostel cooler", "High"),
    ("Elevator trapped three students between floors with alarm bell broken", "High"),
    ("Harassment complaint against senior student requiring immediate disciplinary action", "High"),
    ("Zero marks entered mistakenly in final transcript before placement drive", "High"),
    ("Major sewage overflow flooding ground floor hostel corridor", "High"),
    ("Campus main gate CCTV offline after bike theft in parking lot", "High"),
    ("Laboratory chemical exhaust fan failed filling room with toxic fumes", "High"),
    ("Online fee deduction failed before final exam registration deadline tonight", "High"),
    ("Broken glass door shattering at library entrance poses immediate injury risk", "High"),
    # MEDIUM priority (functional disruptions, delays, non-emergency maintenance)
    ("Hostel WiFi disconnects repeatedly during evening study hours", "Medium"),
    ("Classroom projector in room 302 is blurry and flickers during slides", "Medium"),
    ("College bus route 5 arrives thirty minutes late every morning", "Medium"),
    ("Canteen billing counter has long queues and overcharges by ten rupees", "Medium"),
    ("Bonafide certificate request submitted two weeks ago is still pending", "Medium"),
    ("Internal assignment marks are not updated on the student portal yet", "Medium"),
    ("Air conditioning in seminar hall is not cooling adequately", "Medium"),
    ("Mess food portions in hostel are small and menu lacks variety", "Medium"),
    ("Course syllabus for two subjects is behind schedule before midterms", "Medium"),
    ("Lab computers in block B take ten minutes to boot and lag badly", "Medium"),
    ("Fee receipt was not generated after online bank transfer yesterday", "Medium"),
    ("Canteen tables are sticky and not wiped cleanly during afternoon rush", "Medium"),
    ("Bus pass renewal counter closed unexpectedly during posted afternoon hours", "Medium"),
    ("Attendance portal marked me absent despite biometric punch record", "Medium"),
    ("Hot water geyser in hostel bathroom takes too long to heat", "Medium"),
    ("Library digital journal subscription throws login timeout error", "Medium"),
    ("Cupboard door hinge broken in hostel room 112 needs carpenter repair", "Medium"),
    ("Transport pickup stop shifted two hundred meters without notice", "Medium"),
    ("Duplicate tuition fine appeared in my semester fee ledger", "Medium"),
    ("Re-evaluation application status has not moved for four weeks", "Medium"),
    ("Drinking water fountain pressure is very low on second floor", "Medium"),
    ("Canteen UPI payment stuck pending and staff asked to repay cash", "Medium"),
    ("Parking area lights dim on west side after sunset", "Medium"),
    ("Professor postponed practical lab session twice without new schedule", "Medium"),
    ("Student ID card replacement application pending for three weeks", "Medium"),
    # LOW priority (suggestions, minor conveniences, cosmetic/informational requests)
    ("Suggestion to add more vegetarian salad options in the campus canteen menu", "Low"),
    ("Request to extend library reading room timing by one hour on weekends", "Low"),
    ("Minor paint peeling on outer corridor wall of academic block C", "Low"),
    ("Feedback to display bus timetable neatly on campus notice board", "Low"),
    ("Request for an extra dustbin near the hostel badminton court", "Low"),
    ("Optional feedback to include more reference copies of programming books", "Low"),
    ("Suggestion to accept digital wallet app in addition to UPI at canteen", "Low"),
    ("Minor squeak in classroom 104 door hinge when opened slowly", "Low"),
    ("Informational query about procedure for summer internship bonafide letter", "Low"),
    ("Request to place a wall clock inside the seminar waiting lounge", "Low"),
    ("Suggestion to add herbal tea and fresh fruit counter in cafeteria", "Low"),
    ("Request to plant more shade trees near student parking area", "Low"),
    ("Minor scratch on hostel common room table tennis board", "Low"),
    ("Feedback appreciating helpful library staff and requesting weekend magazine rack", "Low"),
    ("Query regarding optional certificate attestation timings at admin office", "Low"),
    ("Suggestion to add one more evening shuttle trip at 6 PM whenever feasible", "Low"),
    ("Request to update department faculty room numbers on college website", "Low"),
    ("Minor flicker in decorative garden light near main fountain", "Low"),
    ("Feedback to keep extra plastic chairs in canteen overflow balcony", "Low"),
    ("Request for more indoor board games in hostel recreation room", "Low"),
    ("Suggestion to provide bicycle air pump stand near sports complex", "Low"),
    ("Query about when new semester academic calendar PDF will be uploaded", "Low"),
    ("Minor cosmetic crack in plaster outside sports storeroom", "Low"),
    ("Request to add water bottle refill signboards near main block", "Low"),
    ("Suggestion for smoother online feedback form layout on student portal", "Low"),
]


def load_category_dataset(csv_path: str) -> Tuple[List[str], List[str], List[str]]:
    """
    Load 6-category dataset combining template-deduplicated CSV records and extra samples.
    Returns (texts, labels, group_keys) so train/test splitting prevents both exact and template leakage.
    """
    seen_texts = set()
    texts: List[str] = []
    labels: List[str] = []
    groups: List[str] = []

    def add_item(text: str, cat: str):
        clean = " ".join(text.strip().split())
        key = clean.lower()
        if not clean or key in seen_texts or cat not in TARGET_CATEGORIES:
            return
        seen_texts.add(key)
        texts.append(clean)
        labels.append(cat)
        groups.append(f"{cat}::{template_signature(clean)}")

    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                raw_cat = (row.get("category") or "").strip()
                mapped_cat = LEGACY_TO_SIX_CATEGORY.get(raw_cat)
                desc = row.get("description") or ""
                if mapped_cat and desc.strip():
                    add_item(desc, mapped_cat)

    for text, cat in EXTRA_CATEGORY_SAMPLES:
        add_item(text, cat)

    return texts, labels, groups


def load_priority_dataset() -> Tuple[List[str], List[str], List[str]]:
    """Load deduplicated 3-class priority dataset (Low, Medium, High)."""
    seen = set()
    texts: List[str] = []
    labels: List[str] = []
    groups: List[str] = []
    for text, pri in PRIORITY_SAMPLES:
        clean = " ".join(text.strip().split())
        key = clean.lower()
        if not clean or key in seen or pri not in TARGET_PRIORITIES:
            continue
        seen.add(key)
        texts.append(clean)
        labels.append(pri)
        groups.append(f"{pri}::{template_signature(clean)}")
    return texts, labels, groups
