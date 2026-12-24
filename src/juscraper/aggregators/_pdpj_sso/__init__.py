"""Autenticação no SSO do PJe compartilhada por JusBR e PDPJ, que usam o mesmo JWT.

Login pelo gov.br, cache local e renovação entram nos raspadores por :class:`PdpjSsoMixin`.
O 404 de ausência, que as APIs dos dois respondem igual, se lê em :mod:`.ausencia`.
"""
from .credencial import CredencialPdpj
from .mixin import PdpjSsoMixin

__all__ = ["CredencialPdpj", "PdpjSsoMixin"]
