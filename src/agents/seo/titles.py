"""Title optimization utilities for Dev.to articles."""

TITLE_PATTERNS = [
    "{topic}: What You Need to Know",
    "Understanding {topic} in {year}",
    "How {topic} Is Changing {field}",
    "A Deep Dive Into {topic}",
    "{topic}: A Practical Guide for Developers",
    "Why {topic} Matters for AI Engineers",
    "The Rise of {topic}: Analysis and Implications",
    "{topic} Explained: From Theory to Practice",
]


def suggest_titles(topic: str, year: int = 2026, field: str = "AI") -> list[str]:
    """Generate alternative title suggestions based on patterns."""
    return [
        pattern.format(topic=topic, year=year, field=field)
        for pattern in TITLE_PATTERNS
    ]
