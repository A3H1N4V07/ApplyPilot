"""Gold data for the answer-memory retrieval evaluation.

MEMORY: past questions the candidate has already answered (id -> question).
QUERIES: (new question, id of the past question it should find or None if nothing should be offered, kind)
  same   the identical question
  light  reworded but still shares several words
  hard   a real paraphrase that shares almost no words (the case that needs embeddings)
  none   a question nothing in memory answers (the agent must not offer a wrong answer)
"""

MEMORY = {
    "join": "Why do you want to join our company?",
    "project": "Describe a challenging project you worked on.",
    "strengths": "What are your greatest strengths?",
    "weakness": "What is your biggest weakness?",
    "team": "Tell us about a time you worked in a team.",
    "future": "Where do you see yourself in five years?",
    "leaving": "Why are you leaving your current role?",
    "conflict": "Describe a time you handled conflict at work.",
    "deadlines": "How do you prioritize competing deadlines?",
    "languages": "What programming languages are you most comfortable with?",
    "failure": "Tell us about a time you failed and what you learned.",
    "cloud": "What is your experience with cloud infrastructure?",
    "learning": "How do you stay up to date with new technologies?",
    "testing": "Describe your experience with testing and code quality.",
    "lead": "Tell us about a project you led from start to finish.",
    "feedback": "How do you handle feedback and criticism?",
    "motivation": "What motivates you at work?",
    "process": "Tell us about a time you improved a process.",
    "hire": "Why should we hire you?",
    "environment": "Describe your ideal work environment.",
}

QUERIES = [
    ("Why do you want to join our company?", "join", "same"),
    ("What are your greatest strengths?", "strengths", "same"),
    ("How do you prioritize competing deadlines?", "deadlines", "same"),

    ("Why do you want to work at our company?", "join", "light"),
    ("What was the most challenging project you have worked on?", "project", "light"),
    ("What would you say are your key strengths?", "strengths", "light"),
    ("Tell us about a time you worked as part of a team.", "team", "light"),
    ("Where do you see yourself in 5 years?", "future", "light"),
    ("Why do you want to leave your current job?", "leaving", "light"),
    ("What is your experience with testing and code quality?", "testing", "light"),

    ("What drives you to want to be part of our organisation?", "join", "hard"),
    ("What are you weakest at professionally?", "weakness", "hard"),
    ("How do you deal with disagreements among colleagues?", "conflict", "hard"),
    ("How do you decide what to do first when everything is urgent?", "deadlines", "hard"),
    ("Which tools and languages do you code in best?", "languages", "hard"),
    ("Tell us about a setback and the lesson it taught you.", "failure", "hard"),
    ("How do you keep your skills current?", "learning", "hard"),
    ("How do you react when someone points out your mistakes?", "feedback", "hard"),
    ("Tell us about a time you made a workflow more efficient.", "process", "hard"),
    ("What makes you the right candidate for us?", "hire", "hard"),

    ("What is your favourite colour?", None, "none"),
    ("Do you hold a valid driving licence?", None, "none"),
    ("Are you comfortable with frequent international travel?", None, "none"),
    ("What is your date of birth?", None, "none"),
]
