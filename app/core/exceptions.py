class InfrastructureError(Exception):
    """Base infra error"""


class DomainError(Exception):
    """Base domain error"""


class DBError(InfrastructureError):
    pass


class DBConnectionError(DBError):
    pass


class DBIntegrityError(DBError):
    pass


class DBNotFoundError(DBError):
    pass


class DBEmptyListError(DBError):
    pass


class CacheError(InfrastructureError):
    pass


class CacheOperationError(CacheError):
    pass


class CacheConnectionError(CacheError):
    pass

    # USER


class UserError(DomainError):
    pass


class UserNotFound(UserError):
    pass


class UserAlreadyExists(UserError):
    pass


class InvalidCredentials(UserError):
    pass

    # TOKEN


class TokenError(DomainError):
    pass


class TokenNotFound(TokenError):
    pass


class TokenExpired(TokenError):
    pass


class TokenInvalid(TokenError):
    pass


class TokenTypeIncorrect(TokenError):
    pass


class TokenAlreadyRevoked(TokenError):
    pass


class TokenRevoked(TokenError):
    pass


class TokenAlreadyExists(TokenError):
    pass
