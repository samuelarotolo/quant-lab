class QuantlabError(Exception):
    """Base error for the quantlab client."""


class ProviderUnavailableError(QuantlabError):
    """The requested data provider can't serve this request (missing paid key,
    unknown provider, or upstream failure). The message is actionable."""

    def __init__(self, provider: str, reason: str, hint: str, alternatives: list[str]):
        self.provider = provider
        self.reason = reason
        self.hint = hint
        self.alternatives = alternatives
        alt = f" Alternatives: {', '.join(alternatives)}." if alternatives else ""
        super().__init__(f"[{provider}] {reason}: {hint}{alt}")


class AuthError(QuantlabError):
    """Run token missing/expired — only valid while the sandbox run is active."""
