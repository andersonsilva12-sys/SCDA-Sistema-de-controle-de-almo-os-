"""Exceções explícitas das regras de negócio."""


class RegraNegocioError(Exception):
    """Erro base para uma operação incompatível com as regras do domínio."""


class AlunoBloqueadoError(RegraNegocioError):
    """O estudante está dentro do período de bloqueio."""


class PrazoAusenciaExpiradoError(RegraNegocioError):
    """O prazo para avisar ausência já terminou."""


class InscricaoFechadaError(RegraNegocioError):
    """A inscrição ainda não abriu ou o turno já foi encerrado."""


class VagaIndisponivelError(RegraNegocioError):
    """Não há vaga imediata disponível para a operação solicitada."""


class OperacaoConcorrenteError(RegraNegocioError):
    """O documento diário mudou durante uma operação concorrente."""
