"""Build data/seed_candidates.json from public sources.

Run from the repo root:

    python3 scripts/build_seed_candidates.py

Sources (all public, no crawling of job boards):
- storesignalhq/ats-job-boards boards.csv (CC BY 4.0) — downloaded fresh
  from GitHub; the snapshot used for the first build was dated 2026-12-04.
  Only the 8 ATS the repo has adapters for are used.
- CURATED_NAMES: employer names (Peter's target profile) resolved against
  that CSV by slug or normalised company name.
- MANUAL: big-name boards the directory misses, ATS + slug from knowledge
  (each is validated live by scripts/validate_seed_list.py; a 404 is
  reported as unvalidated, never re-guessed).
- WORKDAY: triples from the ApplyPilot public employer registry (GitHub)
  plus triples verified in live myworkdayjobs.com job URLs.

No secrets, no auth.
"""

from __future__ import annotations

import csv
import json
import re
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_URL = ("https://raw.githubusercontent.com/storesignalhq/ats-job-boards/"
           "main/boards.csv")
OUT_PATH = ROOT / "data" / "seed_candidates.json"

DATASET_ATS = ["greenhouse", "lever", "ashby", "smartrecruiters",
               "workable", "recruitee", "personio", "breezy"]
TOP_N_PER_PLATFORM = 40

WORKDAY = [
    # (company, tenant, shard, site, provenance)
    ("TD Bank", "td", "wd3", "TD_Bank_Careers", "applypilot-yaml"),
    ("CIBC", "cibc", "wd3", "search", "applypilot-yaml"),
    ("RBC", "rbc", "wd3", "RBCGLOBAL1", "applypilot-yaml"),
    ("BMO", "bmo", "wd3", "External", "applypilot-yaml"),
    ("Manulife", "manulife", "wd3", "MFCJH_Jobs", "applypilot-yaml"),
    ("Sun Life", "sunlife", "wd3", "Experienced-Jobs", "applypilot-yaml"),
    ("Desjardins", "desjardins", "wd10", "Desjardins", "applypilot-yaml"),
    ("Intact Financial", "intactfc", "wd3", "intactfc", "applypilot-yaml"),
    ("Aviva Canada", "aviva", "wd1", "External", "applypilot-yaml"),
    ("TMX Group", "tmx", "wd3", "TMX_Careers", "applypilot-yaml"),
    ("Brookfield", "brookfield", "wd5", "brookfield", "applypilot-yaml"),
    ("FIS Global", "fis", "wd5", "SearchJobs", "applypilot-yaml"),
    ("Mastercard", "mastercard", "wd1", "CorporateCareers", "applypilot-yaml"),
    ("PayPal", "paypal", "wd1", "jobs", "applypilot-yaml"),
    ("CPP Investments", "cppib", "wd10", "cppinvestments", "applypilot-yaml"),
    ("OMERS", "omers", "wd3", "OMERS_External", "applypilot-yaml"),
    ("Ontario Teachers", "otppb", "wd3", "OntarioTeachers_Careers", "applypilot-yaml"),
    ("PSP Investments", "investpsp", "wd3", "psp_careers", "applypilot-yaml"),
    ("CDPQ", "cdpq", "wd10", "CDPQ", "applypilot-yaml"),
    ("HOOPP", "hoopp", "wd10", "HOOPP", "applypilot-yaml"),
    ("AIMCo", "aimco", "wd10", "AIMCoCareers", "applypilot-yaml"),
    ("BlackBerry", "bb", "wd3", "BlackBerry", "applypilot-yaml"),
    ("Ciena", "ciena", "wd5", "Careers", "applypilot-yaml"),
    ("Workday", "workday", "wd5", "Workday", "applypilot-yaml"),
    ("Salesforce", "salesforce", "wd12", "External_Career_Site", "applypilot-yaml"),
    ("NVIDIA", "nvidia", "wd5", "NVIDIAExternalCareerSite", "applypilot-yaml"),
    ("Netflix", "netflix", "wd1", "Netflix", "applypilot-yaml"),
    ("Cisco", "cisco", "wd5", "Cisco_Careers", "applypilot-yaml"),
    ("Intel", "intel", "wd1", "External", "applypilot-yaml"),
    ("Adobe", "adobe", "wd5", "external_experienced", "applypilot-yaml"),
    ("Motorola Solutions", "motorolasolutions", "wd5", "Careers", "applypilot-yaml"),
    ("Thomson Reuters", "thomsonreuters", "wd5", "External_Career_Site", "applypilot-yaml"),
    ("Moderna", "modernatx", "wd1", "M_tx", "applypilot-yaml"),
    ("ServiceNow", "servicenow", "wd1", "ServiceNowCareers", "applypilot-yaml"),
    ("DocuSign", "docusign", "wd5", "External", "applypilot-yaml"),
    ("Uber", "uber", "wd5", "uberCareers", "applypilot-yaml"),
    ("PwC", "pwc", "wd3", "Global_Experienced_Careers", "applypilot-yaml"),
    ("BDO", "bdo", "wd3", "BDO", "applypilot-yaml"),
    ("TELUS International", "telusinternational", "wd3", "External", "applypilot-yaml"),
    ("TELUS Health", "lifeworks", "wd3", "External", "applypilot-yaml"),
    ("Canadian Tire", "canadiantirecorporation", "wd3", "Enterprise_External_Careers_Site", "applypilot-yaml"),
    ("PC Financial", "myview", "wd3", "pc_financial", "applypilot-yaml"),
    ("CAE", "cae", "wd3", "career", "applypilot-yaml"),
    ("Magna International", "magna", "wd3", "Magna", "applypilot-yaml"),
    ("MLSE", "mlse", "wd3", "MLSE", "applypilot-yaml"),
    ("OLG", "olg", "wd3", "Careers", "applypilot-yaml"),
    ("Enbridge", "enbridge", "wd3", "enbridge_careers", "applypilot-yaml"),
    ("Canadian Solar", "canadiansolar", "wd5", "CanadianSolar", "applypilot-yaml"),
    # Verified in live search results (job URLs on myworkdayjobs.com)
    ("HP", "hp", "wd5", "ExternalCareerSite", "search-verified"),
    ("Philips", "philips", "wd3", "jobs-and-careers", "search-verified"),
    ("Citi", "citi", "wd5", "2", "search-verified"),
    ("Accenture", "accenture", "wd103", "AccentureCareers", "search-verified"),
    ("Micron", "micron", "wd1", "External", "search-verified"),
    ("Applied Materials", "amat", "wd1", "External", "search-verified"),
    ("Target", "target", "wd5", "targetcareers", "search-verified"),
    ("Boeing", "boeing", "wd1", "EXTERNAL_CAREERS", "search-verified"),
    ("Dentsu", "dentsuaegis", "wd3", "DAN_GLOBAL", "search-verified"),
    ("Rakuten", "rakuten", "wd1", "RakutenAsia", "search-verified"),
    ("Procore", "procore", "wd12", "Procore_External_Careers", "search-verified"),
    ("Rapid7", "mymoose", "wd1", "careers", "search-verified"),
    ("ResMed", "resmed", "wd3", "ResMed_External_Careers", "search-verified"),
    ("Rolls-Royce", "rollsroyce", "wd3", "rrpowersystemsearlycareer", "search-verified"),
]


CURATED_NAMES = [
    # AI / devtools
    "Anthropic", "OpenAI", "Perplexity", "Mistral AI", "ElevenLabs", "Runway",
    "Midjourney", "Stability AI", "Cohere", "LangChain", "Replicate",
    "Together AI", "Baseten", "Modal", "Hugging Face", "Supabase", "Vercel",
    "Netlify", "Railway", "Render", "Linear", "Cursor", "Windsurf", "PostHog",
    "Prisma", "PlanetScale", "Neon", "Clerk", "WorkOS", "Sourcegraph",
    "Temporal", "Coder", "Deno", "Bun", "Framer", "Webflow", "Attio", "Clay",
    "Hex", "MotherDuck", "Fivetran", "Airbyte", "n8n", "Make", "Zapier",
    "Retool", "Grafana Labs", "Datadog", "Snyk", "HashiCorp", "GitLab",
    "dbt Labs", "Hightouch", "Census", "Prefect", "Dagster", "Astronomer",
    "Confluent", "Elastic", "MongoDB", "Cockroach Labs", "ClickHouse",
    "DuckDB", "Turso", "Upstash", "Vercel", "Fly.io", "Tailscale", "Twingate",
    "Teleport", "Pulumi", "Spacelift", "env0", "Fireworks AI", "Lambda",
    "CoreWeave", "RunPod", "Anyscale", "Weights & Biases", "Comet",
    "Langfuse", "Weaviate", "Pinecone", "Qdrant", "Chroma", "LlamaIndex",
    "Haystack", "CodiumAI", "Tabnine", "Continue", "Codeium", "Zed",
    "Warp", "Fig", "Bloop", "Graphite", "Aviator", "Trunk", "Buildkite",
    "CircleCI", "Harness", "Codefresh", "Octopus Deploy", "LaunchDarkly",
    "Split", "Statsig", "Amplitude", "Mixpanel", "Heap", "FullStory",
    "LogRocket", "Hotjar", "Contentsquare", "Smartlook", "Mouseflow",
    "Segment", "RudderStack", "Snowplow", "Airbyte", "Hevo", "Estuary",
    "Materialize", "Decodable", "Redpanda", "WarpStream", "NATS", "Temporal",
    # Fintech
    "Stripe", "Plaid", "Affirm", "Chime", "SoFi", "Wise", "Revolut",
    "Checkout.com", "Rapyd", "Brex", "Ramp", "Mercury", "Arc", "Gusto",
    "Rippling", "Deel", "Remote", "Oyster", "Papaya Global", "Monzo",
    "N26", "bunq", "Mollie", "Adyen", "Block", "Square", "Cash App",
    "Klarna", "Coinbase", "Kraken", "Gemini", "Circle", "Chainalysis",
    "Alchemy", "Consensys", "OKX", "Ledger", "Fireblocks", "Copper",
    "Eigen Labs", "Optimism", "Arbitrum", "Polygon", "Solana", "Near",
    "Aptos", "Sui", "Avalanche", "Celestia", "Worldcoin", "Tools for Humanity",
    "Vanta", "Drata", "Secureframe", "Carta", "AngelList", "Assemble",
    "Pulley", "Captable", "Flow", "Pipe", "Capchase", "Clearco",
    # Consumer / marketplace / media
    "Airbnb", "DoorDash", "Instacart", "Lyft", "Uber", "Pinterest", "Snap",
    "Reddit", "Discord", "Twitch", "Roblox", "Unity", "Niantic", "Epic Games",
    "Riot Games", "Supercell", "King", "Zynga", "Peloton", "Whoop",
    "Duolingo", "Babbel", "Busuu", "Coursera", "Udemy", "Udacity",
    "Skillshare", "MasterClass", "Khan Academy", "edX", "Pluralsight",
    "Glassdoor", "ZipRecruiter", "Yelp", "Tripadvisor", "Expedia",
    "Booking.com", "Kayak", "Skyscanner", "Hopper", "Viator", "GetYourGuide",
    "Tiqets", "Omio", "FlixBus", "Trainline", "Bolt", "Tier", "Voi", "Lime",
    "Bird", "Etsy", "Shopify", "Wayfair", "Chewy", "Grubhub", "Toast",
    "Lightspeed", "Square", "Faire", "Ankorstore", "Mirakl", "ChannelAdvisor",
    "New York Times", "Netflix", "Spotify", "Sonos", "Peloton", "Sonos",
    "Warby Parker", "Allbirds", "Away", "Casper", "Glossier", "Everlane",
    "Hims & Hers", "Ro", "Oscar Health", "Tempus", "Flatiron Health",
    "One Medical", "Carbon Health", "GoodRx", "Zocdoc", "Doximity",
    "Teladoc", "Amwell", "Talkspace", "BetterHelp", "Headspace", "Calm",
    "Lyra Health", "Spring Health", "Modern Health", "Two Chairs",
    "Hinge", "Bumble", "Match Group", "Grindr", "Feeld",
    # Enterprise SaaS
    "HubSpot", "Zendesk", "Intercom", "Freshworks", "Zoho", "Pipedrive",
    "Close", "Notion", "Airtable", "Asana", "Monday.com", "ClickUp",
    "Smartsheet", "Wrike", "Miro", "Figma", "Canva", "Loom", "Otter.ai",
    "Gong", "Outreach", "Salesloft", "Clari", "Drift", "Front", "Linear",
    "Height", "Shortcut", "Twilio", "SendGrid", "Mailchimp", "Klaviyo",
    "Braze", "Attentive", "Iterable", "Customer.io", "Postmark", "Resend",
    "Supabase", "Appwrite", "Nhost", "Hasura", "Strapi", "Sanity",
    "Contentful", "Storyblok", "Builder.io", "Optimizely", "VWO",
    "Heap", "FullStory", "LaunchDarkly", "PagerDuty", "Opsgenie", "xMatters",
    "Samsara", "Zscaler", "Cloudflare", "Fastly", "Akamai", "Okta",
    "Auth0", "OneLogin", "1Password", "Dashlane", "Bitwarden", "LastPass",
    "Duo", "CyberArk", "BeyondTrust", "HashiCorp", "Teleport",
    # Remote-first / distributed
    "Automattic", "Buffer", "Doist", "Basecamp", "GitLab", "Zapier",
    "Toptal", "Arc", "Braintrust", "Upwork", "Fiverr", "Contra", "Deel",
    "Remote", "Oyster", "SafetyWing", "Hofy", "Ben", "Navan", "TravelPerk",
    # Nigerian / African tech
    "Andela", "Flutterwave", "Paystack", "Chipper Cash", "Kuda", "Moniepoint",
    "Interswitch", "PiggyVest", "Cowrywise", "Brass", "Anchor", "Kora",
    "Cellulant", "M-KOPA", "Twiga", "Wasoko", "Sendy", "Apollo Agriculture",
    "Sun King", "d.light", "Gebeya", "TalentQL", "TeraWork", "Eden Life",
    "Squad", "TeamApt", "OnePipe", "Mono", "Okra", "Stitch", "Yoco",
    "Peach Payments", "Ozow", "Stitch", "Luno", "VALR", "Yellow Card",
    "Busha", "Quidax", "Bundle", "Nestcoin", "Jambo", "Carry1st",
    # Big tech / enterprise on these ATS
    "HP", "Philips", "Cisco", "Intel", "AMD", "Qualcomm", "Broadcom",
    "Micron", "Applied Materials", "Lam Research", "Seagate", "NetApp",
    "VMware", "Splunk", "ServiceNow", "DocuSign", "Box", "Dropbox",
    "Atlassian", "Samsara", "Toast", "Shopify", "Block", "PayPal",
    "Mastercard", "Visa", "American Express", "Capital One", "Discover",
    "Fiserv", "FIS", "Global Payments", "Worldpay", "Adyen",
    "Thomson Reuters", "RELX", "Wolters Kluwer", "S&P Global", "Moody's",
    "Morningstar", "FactSet", "Bloomberg", "Refinitiv", "IHS Markit",
    "Nike", "Adidas", "Lululemon", "Under Armour", "Puma", "Decathlon",
    "IKEA", "H&M", "Zara", "Inditex", "Primark", "ASOS", "Zalando",
    "About You", "Otto", "Bol.com", "Coolblue", "Wehkamp", "MediaMarkt",
    "Siemens", "Bosch", "ABB", "Schneider Electric", "Honeywell", "3M",
    "General Electric", "GE Vernova", "Rolls-Royce", "Airbus", "Thales",
    "Safran", "Leonardo", "BAE Systems", "RTX", "Lockheed Martin",
    "Northrop Grumman", "Boeing", "General Dynamics", "L3Harris",
    "Accenture", "Deloitte", "PwC", "KPMG", "EY", "Bain", "BCG", "McKinsey",
    "Capgemini", "Cognizant", "Infosys", "TCS", "Wipro", "HCLTech",
    "NTT DATA", "Fujitsu", "Atos", "T-Systems", "Orange", "Vodafone",
    "Deutsche Telekom", "Telefonica", "BT", "Virgin Media O2", "Sky",
    "Comcast", "Charter", "Altice", "Liberty Global",
    "Walmart", "Target", "Lowe's", "Home Depot", "Costco", "TJX", "Dollar Tree",
    "CVS Health", "Walgreens", "Rite Aid", "Kroger", "Albertsons", "Ahold",
    "Tesco", "Sainsbury's", "Carrefour", "Aldi", "Lidl", "REWE", "Edeka",
    "Hilton", "Marriott", "Hyatt", "IHG", "Accor", "Airbnb", "Booking Holdings",
    "Delta", "United Airlines", "American Airlines", "Southwest", "Lufthansa",
    "Air France-KLM", "IAG", "Ryanair", "Wizz Air", "easyJet", "JetBlue",
    "Alaska Airlines", "FedEx", "UPS", "DHL", "Maersk", "MSC", "CMA CGM",
    "Pfizer", "Novartis", "Roche", "Sanofi", "AstraZeneca", "GSK", "Merck",
    "Johnson & Johnson", "Abbott", "Medtronic", "Thermo Fisher", "Danaher",
    "Siemens Healthineers", "Philips", "Bayer", "Boehringer Ingelheim",
    "Eli Lilly", "Novo Nordisk", "Amgen", "Gilead", "Biogen", "Regeneron",
    "Moderna", "BioNTech", "CureVac", "Valneva",
    "Shell", "BP", "TotalEnergies", "Chevron", "ExxonMobil", "Equinor",
    "Eni", "Repsol", "Saudi Aramco", "ADNOC", "Petronas", "Woodside",
    "Unilever", "Nestle", "Danone", "L'Oreal", "Procter & Gamble", "Colgate",
    "Kimberly-Clark", "Reckitt", "Henkel", "Beiersdorf", "Kao", "Shiseido",
    "Coca-Cola", "PepsiCo", "AB InBev", "Heineken", "Diageo", "Pernod Ricard",
    "Mondelez", "Mars", "Hershey", "Nestle", "Kraft Heinz", "General Mills",
    "Kellogg", "Danone", "Ferrero", "Lindt", "Cargill", "ADM", "Bunge",
    "John Deere", "Caterpillar", "Komatsu", "CNH Industrial", "AGCO",
    "Toyota", "Volkswagen", "BMW", "Mercedes-Benz", "Stellantis", "Ford",
    "General Motors", "Honda", "Hyundai", "Kia", "Volvo", "Porsche", "Audi",
    "Renault", "Nissan", "Subaru", "Mazda", "Tesla", "Rivian", "Lucid",
    "NIO", "XPeng", "Li Auto", "BYD", "Polestar", "Lotus",
    "Disney", "Warner Bros Discovery", "Paramount", "NBCUniversal", "Sony",
    "BBC", "ITV", "Channel 4", "RTL", "ProSiebenSat.1", "Axel Springer",
    "Spotify", "Deezer", "SoundCloud", "Tidal", "Pandora", "SiriusXM",
    "iHeartMedia", "Audacy", "Wondery", "Gimlet", "Parcast",
]


MANUAL = [
    # DoorDash hires through regional Greenhouse boards (no plain "doordash").
    ("DoorDash", "greenhouse", "doordashusa"),
    # Nigerian / African tech known on Greenhouse (verify live)
    ("Andela", "greenhouse", "andela"),
    ("Flutterwave", "greenhouse", "flutterwave"),
    ("Paystack", "greenhouse", "paystack"),
    ("M-KOPA", "greenhouse", "mkopa"),
    ("Chipper Cash", "greenhouse", "chippercash"),
    # Big tech / consumer, Greenhouse slug = company name
    ("Shopify", "greenhouse", "shopify"),
    ("Unity", "greenhouse", "unity"),
    ("HashiCorp", "greenhouse", "hashicorp"),
    ("Confluent", "greenhouse", "confluent"),
    ("Retool", "greenhouse", "retool"),
    ("Deel", "greenhouse", "deel"),
    ("Etsy", "greenhouse", "etsy"),
    ("Wayfair", "greenhouse", "wayfair"),
    ("Chewy", "greenhouse", "chewy"),
    ("Grubhub", "greenhouse", "grubhub"),
    ("Zendesk", "greenhouse", "zendesk"),
    ("Automattic", "greenhouse", "automattic"),
    ("Fiverr", "greenhouse", "fiverr"),
    ("Snap", "greenhouse", "snap"),
    ("Uber", "greenhouse", "uber"),
    ("Netflix", "greenhouse", "netflix"),
    ("Sonos", "greenhouse", "sonos"),
    ("Bolt", "greenhouse", "bolt"),
    ("Revolut", "greenhouse", "revolut"),
    ("Klarna", "greenhouse", "klarna"),
    ("Niantic", "greenhouse", "niantic"),
    ("Riot Games", "greenhouse", "riotgames"),
    ("Yelp", "greenhouse", "yelp"),
    ("Skyscanner", "greenhouse", "skyscanner"),
    ("Booking.com", "greenhouse", "bookingcom"),
    ("Expedia Group", "greenhouse", "expediagroup"),
    ("Lime", "greenhouse", "lime"),
    ("New York Times", "greenhouse", "nyt"),
    ("Hims & Hers", "greenhouse", "hims"),
    ("Tempus", "greenhouse", "tempus"),
    ("GoodRx", "greenhouse", "goodrx"),
    ("Loom", "greenhouse", "loom"),
    ("Front", "greenhouse", "front"),
    ("Doist", "greenhouse", "doist"),
    ("Toptal", "greenhouse", "toptal"),
    ("SafetyWing", "greenhouse", "safetywing"),
    ("TravelPerk", "greenhouse", "travelperk"),
    ("Heap", "greenhouse", "heap"),
    ("Deno", "greenhouse", "deno"),
    ("MasterClass", "greenhouse", "masterclass"),
    ("edX", "greenhouse", "edx"),
    # Ashby
    ("Framer", "ashby", "framer"),
    ("Webflow", "ashby", "webflow"),
    ("Replicate", "ashby", "replicate"),
    ("Windsurf", "ashby", "windsurf"),
    ("Stability AI", "ashby", "stabilityai"),
    ("Hex", "ashby", "hex"),
    ("Bun", "ashby", "bun"),
    ("dbt Labs", "greenhouse", "dbt"),
    ("Kraken", "ashby", "kraken.com"),
    ("Kraken Tech", "ashby", "krakentech"),
    # Lever
    ("Glassdoor", "lever", "glassdoor"),
    ("Warby Parker", "lever", "warbyparker"),
    ("Allbirds", "lever", "allbirds"),
    ("Auth0", "lever", "auth0"),
    ("King", "lever", "king"),
    # Workable / Personio
    ("Hotjar", "workable", "hotjar"),
    ("GetYourGuide", "workable", "getyourguide"),
    ("Omio", "personio", "omio"),
]


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def readable(slug):
    parts = re.split(r"[-_]", slug)
    return " ".join(p[:1].upper() + p[1:] for p in parts if p)


def download_csv() -> Path:
    """Download the boards directory (CC BY 4.0, open data)."""
    tmp = Path(tempfile.mktemp(suffix=".csv"))
    urllib.request.urlretrieve(CSV_URL, tmp)
    return tmp


def main():
    csv_path = download_csv()
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["ats"] in DATASET_ATS:
                r["open_jobs"] = int(r["open_jobs"] or 0)
                rows.append(r)
    print(f"dataset rows for our 8 ATS: {len(rows)}")

    by_slug = {}
    by_name = {}
    for r in rows:
        by_slug.setdefault((r["ats"], norm(r["slug"])), []).append(r)
        if r["company_name"]:
            by_name.setdefault(norm(r["company_name"]), []).append(r)

    candidates = []
    seen = set()

    def add(source, board, provenance, csv_jobs=None):
        key = (source, board.get("slug") or board.get("tenant"))
        if key in seen:
            return False
        seen.add(key)
        entry = {"source": source, "board": board, "provenance": provenance}
        if csv_jobs is not None:
            entry["csv_open_jobs"] = csv_jobs
        candidates.append(entry)
        return True

    # 1. Top-N per platform by open jobs (volume anchors, plan formula).
    by_ats = {a: sorted([r for r in rows if r["ats"] == a],
                        key=lambda r: -r["open_jobs"]) for a in DATASET_ATS}
    for ats in DATASET_ATS:
        for r in by_ats[ats][:TOP_N_PER_PLATFORM]:
            company = r["company_name"] or readable(r["slug"])
            add(ats, {"company": company, "slug": r["slug"]},
                f"csv-top{TOP_N_PER_PLATFORM}", csv_jobs=r["open_jobs"])

    # 2. Curated names resolved against the CSV.
    resolved, unresolved = 0, []
    for name in dict.fromkeys(CURATED_NAMES):  # dedupe, keep order
        n = norm(name)
        hit = None
        # exact slug match on any ATS first
        for ats in DATASET_ATS:
            if (ats, n) in by_slug:
                hit = sorted(by_slug[(ats, n)], key=lambda r: -r["open_jobs"])[0]
                break
        if hit is None and n in by_name:
            hit = sorted(by_name[n], key=lambda r: -r["open_jobs"])[0]
        if hit is None:
            unresolved.append(name)
            continue
        company = hit["company_name"] or readable(hit["slug"])
        if add(hit["ats"], {"company": company, "slug": hit["slug"]},
               "csv-curated", csv_jobs=hit["open_jobs"]):
            resolved += 1
    print(f"curated resolved: {resolved}, unresolved: {len(unresolved)}")
    print("unresolved curated names:", ", ".join(unresolved))

    # 3. Manual candidates (only where the CSV did not resolve the name).
    for company, ats, slug in MANUAL:
        add(ats, {"company": company, "slug": slug}, "manual")

    # 4. Workday triples.
    for company, tenant, shard, site, prov in WORKDAY:
        add("workday", {"company": company, "tenant": tenant,
                        "shard": shard, "site": site}, f"workday-{prov}")

    from collections import Counter
    print("candidates:", len(candidates), Counter(c["source"] for c in candidates))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(candidates, f, indent=2, ensure_ascii=False)
    print("wrote", OUT_PATH)


if __name__ == "__main__":
    main()
