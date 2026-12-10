"""Provider-facing errors with retry classification."""


class ProviderError(Exception):
    """Safe provider failure; never includes document content or secrets."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class ProviderNotConfiguredError(ProviderError):
    def __init__(self) -> None:
        super().__init__(
            "provider_not_configured",
            "The AI provider is not configured.",
        )
