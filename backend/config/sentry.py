"""Inicialización opcional de Sentry.

Si el entorno define `SENTRY_DSN`, se envían los errores con contexto (URL,
usuario, versión) para poder enterarse de un fallo en producción sin depender
de los logs de Render. Sin DSN no se hace nada: la app arranca igual.

Variables (todas opcionales salvo SENTRY_DSN):

    SENTRY_DSN=https://...@o123.ingest.sentry.io/456
    SENTRY_ENVIRONMENT=production|staging     (por defecto, production)
    SENTRY_TRACES_RATE=0.0                    (0 = sin trazas; 0.1 = 10 %)
    SENTRY_RELEASE=rcarrogil@<commit>         (opcional)
"""
import os


def init_sentry():
    dsn = (os.environ.get('SENTRY_DSN') or '').strip()
    if not dsn:
        return False

    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration
    except ImportError:  # sin sentry-sdk instalado no se rompe el arranque
        return False

    try:
        trazas = float(os.environ.get('SENTRY_TRACES_RATE', '0'))
    except ValueError:
        trazas = 0.0

    sentry_sdk.init(
        dsn=dsn,
        integrations=[
            DjangoIntegration(),
            # Solo errores: no se envían los warnings del día a día
            LoggingIntegration(level=None, event_level=None),
        ],
        environment=os.environ.get('SENTRY_ENVIRONMENT', 'production'),
        release=os.environ.get('SENTRY_RELEASE') or None,
        traces_sample_rate=max(0.0, min(trazas, 1.0)),
        send_default_pii=False,
        # El ERP maneja datos de clientes: no adjuntar cuerpos de petición
        max_request_body_size='never',
    )
    return True
