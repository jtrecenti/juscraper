"""Autenticação no SSO do PJe compartilhada por JusBR e PDPJ, que usam o mesmo JWT.

Login pelo gov.br, cache local e renovação entram nos raspadores por :class:`PdpjSsoMixin`.
"""
from .credencial import CredencialPdpj
from .mixin import PdpjSsoMixin

__all__ = ["CredencialPdpj", "PdpjSsoMixin"]
