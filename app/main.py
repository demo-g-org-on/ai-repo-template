def classify(text: str) -> str:
    """Stub 'AI' classifier for the POC."""
    return "positive" if "good" in text.lower() else "neutral"
