import csv
import json
from pathlib import Path

D = Path("data")
D.mkdir(exist_ok=True)

PROSPECTS = [
    ("Acme", "Meera Iyer", "meera@acme.example", "Industrial automation", "1200"),
    ("Zoho", "Karthik Raman", "karthik@zoho.example", "Business software", "18000"),
    ("Freshworks", "Anita Rao", "anita@freshworks.example", "SaaS", "5000"),
    ("Infosys", "Rohit Menon", "rohit@infosys.example", "IT services", "300000"),
    ("Wipro", "Divya Nair", "divya@wipro.example", "IT services", "250000"),
    ("Chargebee", "Suresh Kumar", "suresh@chargebee.example", "Billing software", "1000"),
    ("Razorpay", "Pooja Shah", "pooja@razorpay.example", "Fintech", "3000"),
    ("Postman", "Naveen Reddy", "naveen@postman.example", "Developer tools", "700"),
    ("Kissflow", "Lakshmi Devi", "lakshmi@kissflow.example", "Workflow software", "500"),
    ("Darwinbox", "Vikram Singh", "vikram@darwinbox.example", "HR software", "1000"),
    ("Zenith Textiles", "Ravi Kumar", "ravi.zenith.example", "Textiles", "250"),      # invalid on purpose: the email has no @
]
with open(D / "prospects.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["company", "contact_name", "email", "industry", "size"])
    w.writerows(PROSPECTS)

COMPANIES = {
    "acme": (["Acme wins a large automation contract in Pune", "Acme plans to hire 200 engineers this year"],
             ["Factory control systems", "Predictive maintenance software"], ["Manual follow-up with distributors", "Slow quote-to-order cycle"]),
    "zoho": (["Zoho launches an AI assistant for its CRM", "Zoho opens a new data centre in Chennai"],
             ["Zoho CRM", "Zoho Books"], ["Competing with global CRM vendors", "Onboarding very large enterprise customers"]),
    "freshworks": (["Freshworks adds AI agents to its support product", "Freshworks expands its sales team in Europe"],
                   ["Freshdesk", "Freshsales"], ["Long enterprise sales cycles", "Churn in small-business accounts"]),
    "infosys": (["Infosys announces a new cloud practice", "Infosys partners with a European bank"],
                ["Infosys Finacle", "Infosys Topaz"], ["Pressure on margins in IT services", "Attrition of experienced engineers"]),
    "wipro": (["Wipro restructures its consulting business", "Wipro wins a telecom deal in the US"],
              ["Wipro HOLMES", "Cloud migration services"], ["Slower deal conversion", "Talent retention"]),
    "chargebee": (["Chargebee launches usage-based billing", "Chargebee opens an office in Chennai"],
                  ["Subscription billing", "Revenue recognition"], ["Failed payments causing churn", "Complex pricing for enterprise clients"]),
    "razorpay": (["Razorpay expands its corporate banking product", "Razorpay hires a new head of enterprise sales"],
                 ["Payment gateway", "RazorpayX"], ["Fraud and chargebacks", "Merchant onboarding delays"]),
    "postman": (["Postman releases new API governance features", "Postman grows its enterprise team"],
                ["Postman API platform", "Postman Flows"], ["Converting free users to paid teams", "Security reviews slow enterprise deals"]),
    "kissflow": (["Kissflow ships a low-code builder update", "Kissflow signs partners in the Middle East"],
                 ["Kissflow Work Platform", "Kissflow Process"], ["Standing out from larger low-code vendors", "Long trial-to-purchase time"]),
    "darwinbox": (["Darwinbox raises new funding for expansion", "Darwinbox adds an AI recruiting assistant"],
                  ["Darwinbox HCM", "Darwinbox Recruitment"], ["Integrating with legacy payroll systems", "High demand for custom reports"]),
}
names = {p[0].lower(): p[0] for p in PROSPECTS}
json.dump({k: {"company": names[k], "news": n, "products": p, "pain_points": s} for k, (n, p, s) in COMPANIES.items()},
          open(D / "company_data.json", "w", encoding="utf-8"), indent=2)

LINKEDIN = {  # email -> (role, years in role, focus)
    "meera@acme.example": ("Head of Sales", 4, "distributor partnerships"),
    "karthik@zoho.example": ("VP Marketing", 6, "lead generation and CRM adoption"),
    "anita@freshworks.example": ("Director of Partnerships", 3, "channel growth in Europe"),
    "rohit@infosys.example": ("Associate Vice President", 8, "cloud transformation deals"),
    "divya@wipro.example": ("Sales Excellence Lead", 5, "improving deal conversion"),
    "suresh@chargebee.example": ("Chief Revenue Officer", 2, "usage-based pricing"),
    "pooja@razorpay.example": ("Head of Enterprise Sales", 1, "large merchant accounts"),
    "naveen@postman.example": ("Growth Manager", 3, "moving free users to paid plans"),
    "lakshmi@kissflow.example": ("Marketing Director", 5, "product-led growth"),
    "vikram@darwinbox.example": ("VP Customer Success", 4, "retention and reporting"),
}
json.dump({e: {"email": e, "role": r, "years_in_role": y, "focus": f, "summary": f"{r} for {y} years, focused on {f}."}
           for e, (r, y, f) in LINKEDIN.items()}, open(D / "linkedin.json", "w", encoding="utf-8"), indent=2)
print("Created data/prospects.csv (10 valid + 1 invalid row), data/company_data.json, data/linkedin.json")