class InfrastructureError(Exception):
    """Base infra error"""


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
