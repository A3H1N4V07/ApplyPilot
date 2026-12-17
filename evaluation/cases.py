"""Gold data for the evaluation fixtures.

Each case is a saved application page plus what a perfect agent would find and fill:
  fields: question -> {"value": what should end up in the field, "type": optional field type, "options": optional choices,
          "loop": True if only the page loop can fill it}
A case can have several steps (pages reached with Next). "__resume__" means the saved résumé file.
"""

RESUME = {"name": "maya_rao_resume.pdf", "type": "application/pdf"}
DECLARATION = "I confirm the information above is accurate"

CASES = [
    {
        "name": "native",
        "page": "native.html",
        "steps": [{"fields": {
            "First name": {"value": "Maya"},
            "Last name": {"value": "Rao"},
            "Email address": {"value": "maya@example.com", "type": "email"},
            "Mobile phone": {"value": "+91 98765 43210", "type": "tel"},
            "LinkedIn profile": {"value": "https://linkedin.com/in/maya"},
            "Resume": {"value": "__resume__", "type": "file"},
            "Notice period": {"value": "30 days", "type": "dropdown", "options": ["Immediate", "15 days", "30 days", "60 days"]},
            "Highest degree": {"value": "Master's", "type": "dropdown", "options": ["Bachelor's", "Master's", "PhD"]},
            "Are you open to working on-site?": {"value": "Yes", "options": ["Yes", "No"]},
            "Tell us about a data pipeline you built": {"value": "I built a streaming ETL pipeline on Kafka and Spark."},
            DECLARATION: {"value": [DECLARATION], "type": "declaration"},
        }}],
    },
    {
        "name": "combobox",
        "page": "combobox.html",
        "steps": [{"fields": {
            "First Name": {"value": "Maya"},
            "Last Name": {"value": "Rao"},
            "Email": {"value": "maya@example.com", "type": "email"},
            "Resume/CV": {"value": "__resume__", "type": "file"},
            "Country": {"value": "India", "type": "dropdown", "options": ["India", "United States", "Canada", "United Kingdom", "Germany", "Singapore", "Australia"]},
            "Are you legally authorized to work in this country?": {"value": "Yes", "type": "dropdown", "options": ["Yes", "No"]},
            "How did you hear about this job?": {"value": "LinkedIn", "type": "dropdown", "options": ["LinkedIn", "Company website", "Referral", "Job board", "Other"]},
            "GitHub URL": {"value": "https://github.com/maya"},
        }}],
    },
    {
        "name": "latehydrate",
        "page": "latehydrate.html",
        "steps": [{"fields": {
            "First Name": {"value": "Maya"},
            "Last Name": {"value": "Rao"},
            "Email": {"value": "maya@example.com", "type": "email"},
            "Resume/CV": {"value": "__resume__", "type": "file"},
            "Country": {"value": "India", "type": "dropdown", "options": ["India", "United States", "Canada", "United Kingdom", "Germany", "Singapore", "Australia"]},
            "Are you legally authorized to work in this country?": {"value": "Yes", "type": "dropdown", "options": ["Yes", "No"]},
            "How did you hear about this job?": {"value": "LinkedIn", "type": "dropdown", "options": ["LinkedIn", "Company website", "Referral", "Job board", "Other"]},
            "GitHub URL": {"value": "https://github.com/maya"},
        }}],
    },
    {
        "name": "listbox",
        "page": "listbox.html",
        "steps": [{"fields": {
            "Full name": {"value": "Maya Rao"},
            "Email": {"value": "maya@example.com", "type": "email"},
            "Upload your CV": {"value": "__resume__", "type": "file"},
            "Preferred office": {"value": "Pune", "type": "dropdown", "options": ["Pune", "Bengaluru", "Hyderabad", "Remote"]},
            "Employment type": {"value": "Full-time", "type": "dropdown", "options": ["Full-time", "Contract"]},
            "Largest team you have led": {"value": "6-15 people", "type": "dropdown", "options": ["1-5 people", "6-15 people", "16+ people"]},
            "Years of experience": {"value": "4"},
        }}],
    },
    {
        "name": "multistep",
        "page": "multistep.html",
        "steps": [
            {"fields": {
                "First name": {"value": "Maya"},
                "Email": {"value": "maya@example.com", "type": "email"},
                "Resume": {"value": "__resume__", "type": "file"},
            }},
            {"fields": {
                "Years of professional experience": {"value": "3-5", "type": "dropdown", "options": ["0-2", "3-5", "6+"]},
                "Main programming language": {"value": "Python"},
                "Do you need visa sponsorship?": {"value": "No", "options": ["Yes", "No"]},
            }},
        ],
    },
    {
        "name": "exotic",
        "page": "exotic.html",
        "steps": [{"fields": {
            "First name": {"value": "Maya"},
            "Email": {"value": "maya@example.com", "type": "email"},
            "Preferred shift": {"value": "Evening", "loop": True},
            "Work mode": {"value": "Remote", "loop": True},
        }}],
    },
]
