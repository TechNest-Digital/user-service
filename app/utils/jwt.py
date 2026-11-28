import jwt


class JWTOperations:
    def __init__(self, secret: str, algorithm: str) -> None:
        self._secret = secret
        self._algorithm = algorithm

    def create(self, info: dict) -> str:
        return jwt.encode(info, self._secret, algorithm=self._algorithm)

    def decode(self, token: str) -> dict:
        decoded_data = jwt.decode(token, self._secret, algorithms=[self._algorithm])
        return decoded_data
