class MiniCIError(Exception):
    pass


class ValidationError(MiniCIError):
    pass


class NotFoundError(MiniCIError):
    pass


class InvalidTransitionError(MiniCIError):
    pass


class GitError(MiniCIError):
    pass
