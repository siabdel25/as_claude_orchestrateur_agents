from dataclasses import dataclass


class ConnectorError(Exception):
    """Échec d'un appel à un exécutant (réseau, quota, refus, réponse vide…).

    Le routeur intercepte cette exception pour basculer vers le panier suivant.
    Le message ne contient jamais de clé API.
    """


@dataclass(frozen=True)
class CallResult:
    text: str
    tokens_in: int
    tokens_out: int
    model: str  # modèle qui a réellement répondu (peut différer en cas de repli serveur)
