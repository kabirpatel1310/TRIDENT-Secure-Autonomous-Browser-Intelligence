"""Stable error codes. HTTP 422 = invalid message, 409 = conflicting reuse of an ID."""


class ContractError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


class ObjectiveNotFound(ContractError):
    def __init__(self, objective_id: str):
        super().__init__("objective_not_found", f"Unknown objective {objective_id}", 404)
