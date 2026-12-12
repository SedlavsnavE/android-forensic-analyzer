"""Excepciones propias de AFA.

Todas heredan de :class:`AFAError` para que la interfaz y la CLI puedan capturarlas
de forma uniforme sin ocultar errores de programación (que no heredan de ella).
"""


class AFAError(Exception):
    """Error base de AFA."""


class ConfigError(AFAError):
    """Configuración inválida (rutas, variables de entorno)."""


class CaseError(AFAError):
    """Error en la gestión de un caso (crear, abrir, datos inválidos)."""


class EvidenceError(AFAError):
    """Error al registrar o localizar una evidencia."""


class IntegrityError(AFAError):
    """La integridad de una evidencia no pudo garantizarse (hash distinto, archivo ausente)."""


class CustodyError(AFAError):
    """La cadena de custodia está rota o no pudo registrarse un evento."""


class DatabaseError(AFAError):
    """Base de datos del caso inexistente, corrupta o con versión de esquema no soportada."""


class AcquisitionError(AFAError):
    """Error durante la adquisición desde un dispositivo o una herramienta externa."""


class ParserError(AFAError):
    """Error al validar o procesar un artefacto."""
