class ToolError(Exception):
    """An error a tool reports back to the caller (an MCP client or the model).

    `code` is stable and machine-readable; `message` is written for a person or
    a model to act on, and never contains a stack trace.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"
