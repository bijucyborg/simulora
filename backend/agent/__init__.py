"""The chat assistant. It fills in scenarios and explains results; it never writes solver code."""
import os

# Hosted and on-premises installations must not call out to anyone but the chosen model.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
